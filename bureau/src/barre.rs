//! La barre rapide : un raccourci clavier global ouvre, par-dessus n'importe quelle application, une petite fenêtre où écrire à
//! un agent. Les réglages et leurs vérifications sont dans guilde/barre.py ; la page dans guilde/web/statique/barre.* ; le tout
//! est expliqué dans docs/BARRE.md.
//!
//! - Sous Linux, le raccourci passe par le portail du bureau (org.freedesktop.portal.GlobalShortcuts), seul moyen permis par
//!   Wayland : c'est le bureau qui demande l'accord et qui garde la combinaison. Sans portail : X11 si la session est en X11.
//! - Sous Windows, par RegisterHotKey (global-hotkey).
//! - Sans raccourci possible : « flamou --barre », à lier à la main dans les réglages clavier du bureau.
//!
//! Fermée, la barre ne coûte rien : la fenêtre n'existe qu'à la première ouverture, sa page ne garde aucune connexion une fois
//! masquée, et elle est détruite après dix minutes sans servir. Comme partout ici, la page n'a aucun droit sur l'ordinateur :
//! elle parle à la fenêtre par son titre, et n'obtient que les quelques gestes de `ordre()`.

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::Mutex;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use serde_json::{json, Value};
use tauri::webview::{PermissionKind, PermissionResponse};
use tauri::{AppHandle, LogicalPosition, LogicalSize, Manager, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

use crate::{creer, devant, encoder, permis, profil, Etat, FENETRE};

const BARRE: &str = "barre";
const LARGEUR: f64 = 720.0;
const HAUTEUR: f64 = 132.0;
const REPOS_S: u64 = 600; // masquée depuis ce temps : la fenêtre est détruite, et sa mémoire rendue

/// Les deux raccourcis globaux. Refuser l'un n'enlève pas l'autre.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Quoi {
    Barre,
    Montre,
}

impl Quoi {
    #[cfg(target_os = "linux")]
    /// Début du nom du raccourci chez le bureau (guilde/barre.py le reconnaît).
    fn ident(self) -> &'static str {
        match self {
            Quoi::Barre => "flamou-barre",
            Quoi::Montre => "flamou-montre",
        }
    }

    #[cfg(target_os = "linux")]
    fn description(self, langue: &str) -> &'static str {
        match (self, langue) {
            (Quoi::Barre, "en") => "Open the Flamou quick bar",
            (Quoi::Barre, _) => "Ouvrir la barre rapide de Flamou",
            (Quoi::Montre, "en") => "Ask Flamou about the screen",
            (Quoi::Montre, _) => "Montrer l'écran à Flamou",
        }
    }
}

/// Le droit de passer devant, donné par le bureau avec l'appui : (jeton, heure de l'appui).
pub type Appui = Option<(String, u32)>;

#[derive(Default)]
pub struct Barre {
    donnees: Mutex<Option<PathBuf>>,
    lancee: AtomicBool,
    prete: AtomicBool,   // la page est chargée : on peut lui parler
    masquee: AtomicU32,  // change à chaque ouverture ou fermeture, pour la destruction différée
    refus: [AtomicU32; 2], // entre dans le nom du raccourci : GNOME se souvient d'un refus sous l'ancien nom
    appui: Mutex<Appui>, // gardé le temps que la page se charge
    etat: Mutex<Value>,  // la dernière annonce, redite à un Guilde qui redémarre
}

// --- la liaison avec Guilde ---------------------------------------------------------------------

/// Le port et le secret de ce Guilde, dans un fichier que seul cet utilisateur peut lire (application.annoncer).
fn annonce(donnees: &Path) -> Option<(u16, String)> {
    let d: Value = serde_json::from_str(&std::fs::read_to_string(donnees.join(".serveur.json")).ok()?).ok()?;
    let secret = d["secret"].as_str().filter(|s| !s.is_empty() && s.bytes().all(|o| o.is_ascii_alphanumeric() || o == b'-' || o == b'_'))?;
    Some((u16::try_from(d["port"].as_u64()?).ok()?, secret.to_string()))
}

fn poster(port: u16, secret: &str, chemin: &str, corps: &Value, attente: Duration) -> Option<Value> {
    let mut s = TcpStream::connect_timeout(&SocketAddr::from(([127, 0, 0, 1], port)), Duration::from_secs(2)).ok()?;
    s.set_read_timeout(Some(attente)).ok()?;
    let c = corps.to_string();
    write!(s, "POST {chemin} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-Guilde: 1\r\nX-Fenetre: {secret}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{c}", c.len()).ok()?;
    let mut rep = String::new();
    s.take(1 << 20).read_to_string(&mut rep).ok()?;
    let (tete, corps) = rep.split_once("\r\n\r\n")?;
    if !tete.starts_with("HTTP/1.1 200") {
        return None;
    }
    serde_json::from_str(corps).ok()
}

/// Une demande au Guilde que montre cette fenêtre, et à aucun autre (deux copies peuvent tourner sur le même PC).
pub fn demander(app: &AppHandle, chemin: &str, corps: &Value, attente: Duration) -> Option<Value> {
    let donnees = app.state::<Barre>().donnees.lock().unwrap().clone()?;
    let (port, secret) = annonce(&donnees)?;
    let origine = app.state::<Etat>().origine.lock().unwrap().clone()?;
    if Url::parse(&origine).ok()?.port_or_known_default() != Some(port) {
        return None;
    }
    poster(port, &secret, chemin, corps, attente)
}

/// Dit à Guilde où en est le raccourci, sans attendre sa prochaine question.
pub fn annoncer(app: &AppHandle, q: Quoi, d: Value) {
    {
        let barre = app.state::<Barre>();
        let mut e = barre.etat.lock().unwrap();
        if !e.is_object() {
            *e = json!({});
        }
        let e = if q == Quoi::Montre { &mut e["montre"] } else { &mut *e };
        if !e.is_object() {
            *e = json!({});
        }
        for (k, v) in d.as_object().into_iter().flatten() {
            e[k] = v.clone();
        }
    }
    let d = if q == Quoi::Montre { json!({"montre": d}) } else { d };
    let a = app.clone();
    std::thread::spawn(move || demander(&a, "/api/barre/etat", &d, Duration::from_secs(5)));
}

pub fn demarrer(app: &AppHandle, donnees: Option<PathBuf>) {
    let b = app.state::<Barre>();
    if donnees.is_some() {
        *b.donnees.lock().unwrap() = donnees;
    }
    if b.donnees.lock().unwrap().is_none() || b.lancee.swap(true, Ordering::SeqCst) {
        return;
    }
    let a = app.clone();
    std::thread::spawn(move || suivre(a));
}

/// Attend les réglages : une demande reste ouverte jusqu'au prochain changement, il n'y a rien à surveiller entre-temps.
fn suivre(app: AppHandle) {
    let mut rev = String::new();
    let mut suivis = [(Quoi::Barre, None::<u64>, None::<(String, String)>), (Quoi::Montre, None, None)];
    while !app.state::<Etat>().quitte.load(Ordering::SeqCst) {
        let mut corps = app.state::<Barre>().etat.lock().unwrap().clone();
        if !corps.is_object() {
            corps = json!({});
        }
        corps["commande"] = json!(commande());
        corps["rev"] = json!(rev);
        let Some(d) = demander(&app, "/api/barre/liaison", &corps, Duration::from_secs(130)) else {
            std::thread::sleep(Duration::from_secs(3)); // Guilde démarre, redémarre, ou ne connaît pas encore la barre
            continue;
        };
        rev = d["rev"].as_str().unwrap_or_default().to_string();
        #[cfg(windows)]
        {
            let (a, n) = (app.clone(), d["finis"].as_u64().unwrap_or(0) as u32);
            let _ = app.run_on_main_thread(move || crate::pastille::regler(&a, n));
        }
        let langue = if d["langue"].as_str() == Some("en") { "en" } else { "fr" }.to_string();
        for (q, ouvertures, pose) in suivis.iter_mut() {
            let (q, r) = (*q, if *q == Quoi::Montre { &d["montre"] } else { &d });
            let voulu = if r["actif"].as_bool() == Some(true) { r["touches"].as_str().map(|t| (t.to_string(), langue.clone())) } else { None };
            // Même combinaison, autre langue : on ne redemande rien au bureau pour si peu.
            if voulu.as_ref().map(|v| &v.0) != pose.as_ref().map(|p| &p.0) {
                *pose = voulu.clone();
                app.state::<Barre>().refus[q as usize].store(r["refus"].as_u64().unwrap_or(0) as u32, Ordering::SeqCst);
                // L'état d'avant ne vaut plus : redit à Guilde, un ancien refus couperait le raccourci qu'on vient de réactiver.
                {
                    let barre = app.state::<Barre>();
                    let mut e = barre.etat.lock().unwrap();
                    let e = if q == Quoi::Montre { e.get_mut("montre") } else { Some(&mut *e) };
                    if let Some(e) = e.and_then(Value::as_object_mut) {
                        e.remove("etat");
                        e.remove("effectif");
                    }
                }
                let a = app.clone();
                let _ = app.run_on_main_thread(move || raccourci::regler(&a, q, voulu));
            }
            let n = r["ouvrir"].as_u64().unwrap_or(0);
            if ouvertures.is_some_and(|o| n > o) {
                let a = app.clone();
                let _ = app.run_on_main_thread(move || match q {
                    Quoi::Barre => ouvrir(&a, None),
                    Quoi::Montre => crate::montre::appuyer(&a, None),
                });
            }
            *ouvertures = Some(n);
        }
    }
}

/// Ce que l'utilisateur peut lier lui-même à une touche, quand aucun raccourci global n'est possible.
fn commande() -> String {
    let p = std::env::var_os("APPIMAGE").map(PathBuf::from).or_else(|| std::env::current_exe().ok()).unwrap_or_default();
    format!("\"{}\" --barre", p.display())
}

/// « flamou --barre » et « flamou --montre » : demande à la fenêtre déjà ouverte de montrer la barre, sans en lancer une seconde.
pub fn depuis_la_commande(donnees: Option<PathBuf>, chemin: &str) -> i32 {
    let rep = donnees.as_deref().and_then(annonce).and_then(|(port, secret)| poster(port, &secret, chemin, &json!({}), Duration::from_secs(5)));
    if rep.is_some_and(|d| d["ouverte"].as_bool() == Some(true)) {
        return 0;
    }
    eprintln!("{}", if crate::langue_active() == "en" { "Flamou is not open: start it first." } else { "Flamou n'est pas ouvert : lance-le d'abord." });
    1
}

/// « flamou:geste/jeton », d'un bouton de notification de Windows : Guilde vérifie le jeton, tiré au sort pour elle.
/// Rend le code de sortie, ou rien si la notification date d'avant un redémarrage : Flamou s'ouvre alors, avec le rappel dedans.
pub fn bouton_de_notification(donnees: Option<PathBuf>, adresse: &str) -> Option<i32> {
    let Some((geste, jeton)) = lire_bouton(adresse) else { return Some(1) };
    let rep = donnees.as_deref().and_then(annonce)
        .and_then(|(port, secret)| poster(port, &secret, "/api/barre/notification", &json!({"geste": geste, "jeton": jeton}), Duration::from_secs(8)));
    rep.is_some_and(|d| d["ouverte"].as_bool() == Some(true)).then_some(0)
}

fn lire_bouton(adresse: &str) -> Option<(&str, &str)> {
    let (geste, jeton) = adresse.strip_prefix("flamou:")?.trim_end_matches('/').split_once('/')?;
    let simple = |t: &str| (1..=64).contains(&t.len()) && t.bytes().all(|o| o.is_ascii_alphanumeric() || o == b'-' || o == b'_');
    (simple(geste) && simple(jeton)).then_some((geste, jeton))
}

// --- la fenêtre --------------------------------------------------------------------------------

/// Le raccourci vient de servir : le Profil le dit.
pub fn servi(app: &AppHandle, q: Quoi) {
    annoncer(app, q, json!({"appui": SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs())}));
}

fn appuyer(app: &AppHandle, q: Quoi, appui: Appui) {
    match q {
        Quoi::Barre => basculer(app, appui),
        Quoi::Montre => crate::montre::appuyer(app, appui),
    }
}

/// Le raccourci : ouvre la barre, la ramène devant si on l'avait quittée, ou la ferme si on est dedans.
fn basculer(app: &AppHandle, appui: Appui) {
    servi(app, Quoi::Barre);
    match app.get_webview_window(BARRE) {
        Some(f) if f.is_visible().unwrap_or(false) && f.is_focused().unwrap_or(false) => dire(&f, "fermer()"),
        _ => ouvrir(app, appui),
    }
}

pub fn ouvrir(app: &AppHandle, appui: Appui) {
    let b = app.state::<Barre>();
    b.masquee.fetch_add(1, Ordering::SeqCst);
    *b.appui.lock().unwrap() = appui;
    match app.get_webview_window(BARRE) {
        Some(f) if b.prete.load(Ordering::SeqCst) => montrer(app, &f),
        Some(_) => {} // la page se charge : elle dira quand elle est prête
        None => construire(app),
    }
}

fn dire(f: &WebviewWindow, js: &str) {
    let _ = f.eval(format!("window.flamouBarre?.{js}"));
}

fn montrer(app: &AppHandle, f: &WebviewWindow) {
    let appui = app.state::<Barre>().appui.lock().unwrap().take();
    if !f.is_visible().unwrap_or(false) {
        placer(app, f);
    }
    let _ = f.show();
    let _ = f.set_always_on_top(true);
    prendre_le_clavier(f, appui);
    dire(f, "ouvrir()");
}

/// Wayland et les bureaux X11 refusent qu'une fenêtre se mette devant toute seule. Le jeton reçu avec l'appui prouve que c'est
/// l'utilisateur qui la demande.
#[cfg(target_os = "linux")]
pub fn prendre_le_clavier(f: &WebviewWindow, appui: Appui) {
    use gtk::prelude::*;
    if let (Ok(g), Some((jeton, quand))) = (f.gtk_window(), appui) {
        if !jeton.is_empty() {
            g.set_startup_id(&jeton);
        }
        g.present_with_time(quand);
    }
    let _ = f.set_focus();
}

#[cfg(not(target_os = "linux"))]
pub fn prendre_le_clavier(f: &WebviewWindow, _: Appui) {
    let _ = f.set_focus();
}

/// En haut au milieu de l'écran où est la souris (Wayland ne le dit pas : l'écran principal).
fn placer(app: &AppHandle, f: &WebviewWindow) {
    let souris = app.cursor_position().ok().and_then(|p| app.monitor_from_point(p.x, p.y).ok().flatten());
    let Some(m) = souris.or_else(|| app.primary_monitor().ok().flatten()) else { return };
    let (z, s) = (m.work_area(), m.scale_factor());
    let (p, d) = (z.position.to_logical::<f64>(s), z.size.to_logical::<f64>(s));
    let _ = f.set_position(LogicalPosition::new(p.x + ((d.width - LARGEUR) / 2.0).max(0.0), p.y + d.height * 0.18));
}

fn construire(app: &AppHandle) {
    let Some(origine) = app.state::<Etat>().origine.lock().unwrap().clone() else { return };
    let Ok(url) = Url::parse(&format!("{origine}/s/barre.html")) else { return };
    app.state::<Barre>().prete.store(false, Ordering::SeqCst);
    let (a, o) = (app.clone(), origine);
    let f = WebviewWindowBuilder::new(app, BARRE, WebviewUrl::External(url))
        .title("Flamou")
        .transparent(true)
        .background_color(tauri::window::Color(0, 0, 0, 0))
        .decorations(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .shadow(false)
        .visible(false)
        .inner_size(LARGEUR, HAUTEUR)
        .data_directory(profil()) // le même que la fenêtre principale : appairée une fois, elle l'est aussi
        .on_navigation(move |u| permis(&a, u))
        .on_new_window(|_, _| tauri::webview::NewWindowResponse::Deny)
        // Le micro, pour la dictée, et rien d'autre ; et seulement pour la page de Flamou.
        .on_permission_request(move |w, genre| match genre {
            PermissionKind::Microphone if w.url().is_ok_and(|u| u.origin().ascii_serialization() == o) => PermissionResponse::Allow,
            _ => PermissionResponse::Deny,
        })
        .on_document_title_changed(|f, titre| {
            if let Some(reste) = titre.strip_prefix("flamou-barre:") {
                // « numéro:ordre:suite » : le numéro rend chaque titre différent du précédent
                let mut m = reste.splitn(3, ':').skip(1);
                ordre(&f, m.next().unwrap_or(""), m.next().unwrap_or(""));
            }
        })
        .build();
    match f {
        Ok(f) => micro(&f),
        Err(e) => eprintln!("barre rapide impossible : {e}"),
    }
}

/// WebKitGTK n'offre le micro aux pages que si on le lui demande.
#[cfg(target_os = "linux")]
fn micro(f: &WebviewWindow) {
    let _ = f.with_webview(|w| {
        use webkit2gtk::{SettingsExt, WebViewExt};
        if let Some(s) = w.inner().settings() {
            s.set_enable_media_stream(true);
        }
    });
}

#[cfg(not(target_os = "linux"))]
fn micro(_: &WebviewWindow) {}

/// Tout ce que la page peut demander à la fenêtre.
fn ordre(f: &WebviewWindow, quoi: &str, suite: &str) {
    let app = f.app_handle().clone();
    let b = app.state::<Barre>();
    match quoi {
        "prete" => {
            b.prete.store(true, Ordering::SeqCst);
            montrer(&app, f);
        }
        "hauteur" => {
            if let Ok(h) = suite.parse::<f64>() {
                let _ = f.set_size(LogicalSize::new(LARGEUR, h.clamp(60.0, 640.0)));
            }
        }
        "fermer" | "garder" => {
            let _ = f.hide();
            let tour = b.masquee.fetch_add(1, Ordering::SeqCst) + 1;
            if quoi == "fermer" {
                detruire_plus_tard(&app, tour); // « garder » : un texte commencé ne doit pas se perdre
            }
        }
        "fil" => {
            let _ = f.hide();
            let chemin = format!("/#/fil/{}", encoder(suite));
            plus_tard(&app, move |app| conversation(app, &chemin));
        }
        "code" => {
            donner_un_code(&app, BARRE, "flamouBarre");
        }
        _ => {}
    }
}

/// Une page pas encore appairée : un code à usage unique, demandé avec le secret local, donné à la page de Flamou seulement.
/// Hors de la réponse d'une page. Sous Windows, créer une fenêtre pendant que WebView2 attend cette réponse les bloque toutes ; et
/// `run_on_main_thread`, appelé depuis le fil des fenêtres, n'attend pas : il faut partir d'un autre fil.
pub fn plus_tard(app: &AppHandle, quoi: impl FnOnce(&AppHandle) + Send + 'static) {
    let a = app.clone();
    std::thread::spawn(move || {
        let b = a.clone();
        let _ = a.run_on_main_thread(move || quoi(&b));
    });
}

pub fn donner_un_code(app: &AppHandle, fenetre: &'static str, nom_js: &'static str) {
    let a = app.clone();
    std::thread::spawn(move || {
        let code = demander(&a, "/api/barre/code", &json!({}), Duration::from_secs(5))
            .and_then(|d| d["code"].as_str().filter(|c| c.bytes().all(|o| o.is_ascii_alphanumeric())).map(str::to_string))
            .unwrap_or_default();
        let b = a.clone();
        let _ = a.run_on_main_thread(move || {
            if let Some(f) = b.get_webview_window(fenetre) {
                let _ = f.eval(format!("window.{nom_js}?.code('{code}')"));
            }
        });
    });
}

fn detruire_plus_tard(app: &AppHandle, tour: u32) {
    let repos = std::env::var("FLAMOU_BARRE_REPOS_S").ok().and_then(|v| v.parse().ok()).unwrap_or(REPOS_S);
    let a = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_secs(repos));
        let b = a.clone();
        let _ = a.run_on_main_thread(move || {
            let e = b.state::<Barre>();
            if e.masquee.load(Ordering::SeqCst) == tour {
                e.prete.store(false, Ordering::SeqCst);
                if let Some(f) = b.get_webview_window(BARRE) {
                    let _ = f.destroy();
                }
            }
        });
    });
}

/// La conversation complète, dans la fenêtre de Flamou : même profil que la barre, donc déjà appairée.
pub fn conversation(app: &AppHandle, chemin: &str) {
    let Some(origine) = app.state::<Etat>().origine.lock().unwrap().clone() else { return };
    let Ok(u) = Url::parse(&format!("{origine}{chemin}")) else { return };
    match app.get_webview_window(FENETRE) {
        Some(f) => {
            let _ = f.navigate(u);
            devant(app);
        }
        None => creer(app, WebviewUrl::External(u)),
    }
}

// --- le raccourci global ------------------------------------------------------------------------

mod raccourci {
    use super::*;
    use global_hotkey::{hotkey::HotKey, Error, GlobalHotKeyEvent, GlobalHotKeyManager, HotKeyState};
    use std::cell::RefCell;

    thread_local! {
        static TOUCHES: RefCell<[Option<(GlobalHotKeyManager, HotKey)>; 2]> = const { RefCell::new([None, None]) };
    }

    /// Pose la combinaison (« ctrl+alt+f »), ou l'enlève. Toujours sur le fil des fenêtres.
    pub fn regler(app: &AppHandle, q: Quoi, voulu: Option<(String, String)>) {
        TOUCHES.with(|t| {
            if let Some((m, k)) = t.borrow_mut()[q as usize].take() {
                let _ = m.unregister(k);
            }
        });
        #[cfg(target_os = "linux")]
        super::portail::regler(app, q, voulu);
        #[cfg(not(target_os = "linux"))]
        if let Some((touches, _)) = voulu {
            poser(app, q, &touches);
        }
    }

    /// Windows, et Linux en session X11 sans portail.
    pub fn poser(app: &AppHandle, q: Quoi, touches: &str) {
        let moyen = if cfg!(windows) { "windows" } else { "x11" };
        let etat = match essayer(app, q, touches) {
            Ok(()) => "pret",
            Err(Error::AlreadyRegistered(_)) => "pris",
            Err(e) => {
                eprintln!("raccourci global impossible : {e}");
                // Windows ne dit pas toujours pourquoi : le plus souvent, un autre programme tient déjà la combinaison.
                if matches!(e, Error::FailedToRegister(_) | Error::OsError(_)) { "pris" } else { "erreur" }
            }
        };
        annoncer(app, q, json!({"etat": etat, "moyen": moyen, "effectif": touches}));
    }

    fn essayer(app: &AppHandle, q: Quoi, touches: &str) -> Result<(), Error> {
        let k: HotKey = pour_hotkey(touches).parse().map_err(Error::HotKeyParseError)?;
        let m = GlobalHotKeyManager::new()?;
        m.register(k)?;
        let a = app.clone();
        GlobalHotKeyEvent::set_event_handler(Some(move |e: GlobalHotKeyEvent| {
            if e.state() == HotKeyState::Released {
                let (b, id) = (a.clone(), e.id());
                // Un seul écouteur pour les deux raccourcis : le numéro dit lequel.
                let _ = a.run_on_main_thread(move || {
                    let q = TOUCHES.with(|t| [Quoi::Barre, Quoi::Montre].into_iter().find(|q| t.borrow()[*q as usize].as_ref().is_some_and(|(_, k)| k.id() == id)));
                    if let Some(q) = q {
                        appuyer(&b, q, None);
                    }
                });
            }
        }));
        TOUCHES.with(|t| t.borrow_mut()[q as usize] = Some((m, k)));
        Ok(())
    }

    pub fn pour_hotkey(touches: &str) -> String {
        touches.split('+').map(|m| match m {
            "ctrl" => "Control".to_string(),
            "alt" => "Alt".to_string(),
            "maj" => "Shift".to_string(),
            "super" => "Super".to_string(),
            "space" => "Space".to_string(),
            _ if m.len() > 1 => m.to_ascii_uppercase(), // F1 à F12
            _ if m.bytes().all(|o| o.is_ascii_digit()) => format!("Digit{m}"),
            _ => format!("Key{}", m.to_ascii_uppercase()),
        }).collect::<Vec<_>>().join("+")
    }
}

#[cfg(target_os = "linux")]
mod portail {
    use super::*;
    use gtk::gio::{self, prelude::*, DBusCallFlags, DBusConnection, DBusConnectionFlags, DBusSignalFlags};
    use gtk::glib::{self, variant::ObjectPath, Variant};
    use std::cell::{Cell, RefCell};
    use std::collections::HashMap;
    use std::rc::Rc;

    const NOM: &str = "org.freedesktop.portal.Desktop";
    const CHEMIN: &str = "/org/freedesktop/portal/desktop";
    const RACCOURCIS: &str = "org.freedesktop.portal.GlobalShortcuts";
    type Options = HashMap<String, Variant>;

    /// Un raccourci voulu : lequel, sa combinaison, la langue de sa description, et son nom chez le bureau.
    #[derive(Clone)]
    struct Voulu {
        q: Quoi,
        touches: String,
        langue: String,
        ident: String,
    }
    type Voulus = Rc<Vec<Voulu>>;

    // GNOME garde une seule liste par application, et chaque demande la remplace : les raccourcis se demandent donc ensemble.
    // Demandés chacun de son côté, l'un effacerait l'accord de l'autre, et la question reviendrait à chaque ouverture de session.
    thread_local! {
        static LIAISON: RefCell<Option<DBusConnection>> = const { RefCell::new(None) }; // la fermer rend les raccourcis
        static TOUR: Cell<u32> = const { Cell::new(0) }; // une réponse d'un réglage abandonné ne compte plus
        static VOULUS: RefCell<[Option<(String, String)>; 2]> = const { RefCell::new([None, None]) };
        static ACCORDES: RefCell<[Option<String>; 2]> = const { RefCell::new([None, None]) }; // les noms que le bureau a déjà acceptés
    }

    fn courant(tour: u32) -> bool {
        TOUR.with(|t| t.get()) == tour
    }

    pub fn regler(app: &AppHandle, q: Quoi, voulu: Option<(String, String)>) {
        VOULUS.with(|v| v.borrow_mut()[q as usize] = voulu);
        reposer(app, 100);
    }

    /// Rend tout, puis redemande tout. Un court délai : au démarrage, les deux réglages arrivent l'un après l'autre.
    fn reposer(app: &AppHandle, attente_ms: u64) {
        let tour = TOUR.with(|t| {
            t.set(t.get() + 1);
            t.get()
        });
        if let Some(c) = LIAISON.with(|l| l.borrow_mut().take()) {
            c.close(gio::Cancellable::NONE, |_| {});
        }
        let a = app.clone();
        glib::timeout_add_local_once(Duration::from_millis(attente_ms), move || {
            if !courant(tour) {
                return;
            }
            let voulus: Vec<Voulu> = [Quoi::Barre, Quoi::Montre].into_iter().filter_map(|q| {
                let (touches, langue) = VOULUS.with(|v| v.borrow()[q as usize].clone())?;
                // Le nom porte la combinaison : une fois un nom accepté, le bureau garde sa touche et ignore celle qu'on propose.
                let refus = a.state::<Barre>().refus[q as usize].load(Ordering::SeqCst);
                let ident = format!("{}-{}{}", q.ident(), touches.replace('+', "-"), if refus > 0 { format!("-{refus}") } else { String::new() });
                Some(Voulu { q, touches, langue, ident })
            }).collect();
            if !voulus.is_empty() {
                commencer(&a, Rc::new(voulus), tour, 0);
            }
        });
    }

    fn commencer(app: &AppHandle, voulus: Voulus, tour: u32, essai: u32) {
        let cx = gio::dbus_address_get_for_bus_sync(gio::BusType::Session, gio::Cancellable::NONE).and_then(|a| {
            // Une liaison à nous : le portail veut connaître l'application avant toute autre demande, et la fermer rend tout.
            DBusConnection::for_address_sync(&a, DBusConnectionFlags::AUTHENTICATION_CLIENT | DBusConnectionFlags::MESSAGE_BUS_CONNECTION, None, gio::Cancellable::NONE)
        });
        let Ok(cx) = cx else { return sans_portail(app, &voulus) };
        LIAISON.with(|l| *l.borrow_mut() = Some(cx.clone()));
        // Le bureau montre le nom de l'application et retient son accord d'après sa fiche de menu (flamou.desktop). Sans fiche,
        // il refuse ce nom et se débrouille : on continue.
        let a = app.clone();
        let c = cx.clone();
        cx.call(Some(NOM), CHEMIN, "org.freedesktop.host.portal.Registry", "Register", Some(&("flamou", Options::new()).to_variant()), None, DBusCallFlags::NONE, 8000, gio::Cancellable::NONE, move |_| {
            if !courant(tour) {
                return;
            }
            let (b, c2) = (a.clone(), c.clone());
            let proprietes = (RACCOURCIS, "version").to_variant();
            c.call(Some(NOM), CHEMIN, "org.freedesktop.DBus.Properties", "Get", Some(&proprietes), None, DBusCallFlags::NONE, 8000, gio::Cancellable::NONE, move |r| {
                if !courant(tour) {
                    return;
                }
                if r.is_ok() {
                    ouvrir_session(&b, &c2, voulus, tour);
                } else if essai < 2 {
                    // À l'ouverture de la session, le portail peut arriver après nous.
                    glib::timeout_add_seconds_local_once(5, move || {
                        if courant(tour) {
                            commencer(&b, voulus, tour, essai + 1);
                        }
                    });
                } else {
                    sans_portail(&b, &voulus);
                }
            });
        });
    }

    fn sans_portail(app: &AppHandle, voulus: &[Voulu]) {
        for v in voulus {
            if std::env::var("XDG_SESSION_TYPE").is_ok_and(|t| t == "x11") {
                raccourci::poser(app, v.q, &v.touches);
            } else {
                annoncer(app, v.q, json!({"etat": "indisponible", "commande": commande()}));
            }
        }
    }

    /// Une demande au portail : la réponse arrive par un signal, à une adresse qu'on connaît d'avance.
    fn demande(cx: &DBusConnection, methode: &str, jeton: &str, args: Variant, suite: impl FnOnce(u32, HashMap<String, Variant>) + 'static) {
        let nom = cx.unique_name().map(|n| n.trim_start_matches(':').replace('.', "_")).unwrap_or_default();
        let chemin = format!("/org/freedesktop/portal/desktop/request/{nom}/{jeton}");
        let suite = Rc::new(RefCell::new(Some(suite)));
        let s = suite.clone();
        cx.signal_subscribe(Some(NOM), Some("org.freedesktop.portal.Request"), Some("Response"), Some(&chemin), None, DBusSignalFlags::NONE, move |_, _, _, _, _, v| {
            if let (Some(f), Some((code, d))) = (s.borrow_mut().take(), v.get::<(u32, HashMap<String, Variant>)>()) {
                f(code, d);
            }
        });
        cx.call(Some(NOM), CHEMIN, RACCOURCIS, methode, Some(&args), None, DBusCallFlags::NONE, 30_000, gio::Cancellable::NONE, move |r| {
            if let Err(e) = r {
                eprintln!("portail des raccourcis : {e}");
                if let Some(f) = suite.borrow_mut().take() {
                    f(3, HashMap::new());
                }
            }
        });
    }

    fn options(paires: &[(&str, &str)]) -> Options {
        paires.iter().map(|(k, v)| (k.to_string(), v.to_variant())).collect()
    }

    fn ouvrir_session(app: &AppHandle, cx: &DBusConnection, voulus: Voulus, tour: u32) {
        let (a, c) = (app.clone(), cx.clone());
        demande(cx, "CreateSession", "session", (options(&[("handle_token", "session"), ("session_handle_token", "flamou")]),).to_variant(), move |code, d| {
            if !courant(tour) {
                return;
            }
            match d.get("session_handle").and_then(|s| s.str().map(str::to_string)) {
                Some(session) if code == 0 => lier(&a, &c, session, voulus, tour),
                _ => sans_portail(&a, &voulus),
            }
        });
    }

    fn lier(app: &AppHandle, cx: &DBusConnection, session: String, voulus: Voulus, tour: u32) {
        let Ok(chemin) = ObjectPath::try_from(session.clone()) else { return sans_portail(app, &voulus) };
        let ecouter = |signal: &str, f: Box<dyn Fn(&AppHandle, &Variant)>| {
            let (a, s) = (app.clone(), session.clone());
            cx.signal_subscribe(Some(NOM), Some(RACCOURCIS), Some(signal), Some(CHEMIN), None, DBusSignalFlags::NONE, move |_, _, _, _, _, v| {
                if courant(tour) && v.n_children() > 1 && v.child_value(0).str() == Some(s.as_str()) {
                    f(&a, v);
                }
            });
        };
        // Au relâchement, pas à l'appui : la touche encore enfoncée se répéterait dans la barre (« fffff »).
        let vs = voulus.clone();
        ecouter("Deactivated", Box::new(move |a, v| {
            let nom = v.child_value(1);
            let Some(q) = vs.iter().find(|x| nom.str() == Some(x.ident.as_str())).map(|x| x.q) else { return };
            let quand = v.child_value(2).get::<u64>().unwrap_or(0) as u32;
            let jeton = v.child_value(3).get::<HashMap<String, Variant>>().and_then(|d| d.get("activation_token").and_then(|j| j.str().map(str::to_string))).unwrap_or_default();
            appuyer(a, q, Some((jeton, quand)));
        }));
        // Changé ou enlevé dans les réglages du bureau.
        let vs = voulus.clone();
        ecouter("ShortcutsChanged", Box::new(move |a, v| dire_poses(a, &vs, &v.child_value(1))));
        let raccourcis: Vec<(String, Options)> = voulus.iter().map(|v| (v.ident.clone(), options(&[
            ("description", v.q.description(&v.langue)),
            ("preferred_trigger", &declencheur(&v.touches)),
        ]))).collect();
        for v in voulus.iter() {
            annoncer(app, v.q, json!({"etat": "attente", "moyen": "portail", "effectif": ""}));
        }
        let (a, c) = (app.clone(), cx.clone());
        demande(cx, "BindShortcuts", "lier", (chemin, raccourcis, "", options(&[("handle_token", "lier")])).to_variant(), move |code, d| {
            if !courant(tour) {
                return;
            }
            match d.get("shortcuts") {
                // GNOME répond aussi à « Annuler » par une liste sans aucune touche.
                Some(liste) if code == 0 && voulus.iter().any(|v| pose(v, liste).is_some()) => {
                    dire_poses(&a, &voulus, liste);
                    surveiller_le_portail(&a, &c, tour);
                }
                // 1 : annulé par l'utilisateur ; 2 : selon les versions, GNOME répond ainsi à « Annuler »
                _ => refuser(&a, &voulus, code),
            }
        });
    }

    /// « Annuler » vaut pour toute la demande, mais la question portait sur ce qui est nouveau : un raccourci déjà accepté reste voulu.
    /// Guilde coupe celui qu'on lui dit refusé, ce qui redemande les autres.
    fn refuser(app: &AppHandle, voulus: &[Voulu], code: u32) {
        let etat = if code == 3 { "erreur" } else { "refuse" };
        let deja = |v: &&Voulu| ACCORDES.with(|a| a.borrow()[v.q as usize].as_deref() == Some(v.ident.as_str()));
        let nouveaux: Vec<&Voulu> = voulus.iter().filter(|v| !deja(v)).collect();
        for v in if nouveaux.is_empty() { voulus.iter().collect() } else { nouveaux } {
            annoncer(app, v.q, json!({"etat": etat}));
        }
    }

    fn pose(v: &Voulu, liste: &Variant) -> Option<String> {
        let r = liste.iter().find(|r| r.child_value(0).str() == Some(v.ident.as_str()))?;
        let d = r.child_value(1).get::<HashMap<String, Variant>>()?;
        d.get("trigger_description")?.str().filter(|t| !t.is_empty()).map(str::to_string)
    }

    /// Les combinaisons vraiment posées : « Press <Control><Alt>f ». Vide ou absente : l'utilisateur l'a enlevée.
    fn dire_poses(app: &AppHandle, voulus: &[Voulu], liste: &Variant) {
        for v in voulus {
            let pose = pose(v, liste);
            ACCORDES.with(|a| a.borrow_mut()[v.q as usize] = pose.as_ref().map(|_| v.ident.clone()));
            match pose {
                Some(t) => annoncer(app, v.q, json!({"etat": "pret", "moyen": "portail", "effectif": t})),
                None => annoncer(app, v.q, json!({"etat": "refuse", "moyen": "portail", "effectif": ""})),
            }
        }
    }

    /// Le portail redémarre (mise à jour, plantage) : nos raccourcis sont partis avec lui, on les repose. L'accord est gardé.
    fn surveiller_le_portail(app: &AppHandle, cx: &DBusConnection, tour: u32) {
        let a = app.clone();
        cx.signal_subscribe(Some("org.freedesktop.DBus"), Some("org.freedesktop.DBus"), Some("NameOwnerChanged"), Some("/org/freedesktop/DBus"), Some(NOM), DBusSignalFlags::NONE, move |_, _, _, _, _, v| {
            if courant(tour) && v.child_value(2).str().is_some_and(|n| !n.is_empty()) {
                reposer(&a, 1000);
            }
        });
    }

    fn declencheur(touches: &str) -> String {
        touches.split('+').map(|m| match m {
            "ctrl" => "CTRL".to_string(),
            "alt" => "ALT".to_string(),
            "maj" => "SHIFT".to_string(),
            "super" => "LOGO".to_string(),
            "space" => "space".to_string(),
            _ if m.len() > 1 => m.to_ascii_uppercase(),
            _ => m.to_string(),
        }).collect::<Vec<_>>().join("+")
    }
}

#[cfg(test)]
mod essais {
    use super::*;

    #[test]
    fn combinaisons_lisibles_par_windows_et_x11() {
        for t in ["ctrl+alt+f", "ctrl+alt+space", "super+j", "ctrl+maj+1", "ctrl+alt+f9"] {
            assert!(raccourci::pour_hotkey(t).parse::<global_hotkey::hotkey::HotKey>().is_ok(), "{t}");
        }
    }

    #[test]
    fn boutons_de_notification() {
        assert_eq!(lire_bouton("flamou:reporter/Ab-9_z"), Some(("reporter", "Ab-9_z")));
        assert_eq!(lire_bouton("flamou:reporter/Ab-9_z/"), Some(("reporter", "Ab-9_z")));
        for faux in ["http://x/y", "flamou:", "flamou:a", "flamou:a/", "flamou:a/b c", "flamou:a/\"--url", "flamou:a/b/c"] {
            assert_eq!(lire_bouton(faux), None, "{faux}");
        }
    }
}

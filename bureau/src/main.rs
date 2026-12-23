//! La fenêtre de Flamou : elle lance Guilde (Python, à côté d'elle), montre son interface, et tient l'icône près de l'horloge.
//! Tout le reste se décide dans guilde/application.py, qui décrit aussi leur dialogue (une ligne de JSON à la fois).
//!
//! La page n'a aucun droit sur l'ordinateur : aucune commande ne lui est offerte. Elle ne va que sur Guilde ; un lien vers
//! l'extérieur part dans le navigateur de l'utilisateur.

#![cfg_attr(windows, windows_subsystem = "windows")]

use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder};

const FENETRE: &str = "principale";
const OVERLAY_PC: &str = "overlay-pc";
const RELANCER: i32 = 75;

#[derive(Default)]
struct Etat {
    entree: Mutex<Option<ChildStdin>>,
    origine: Mutex<Option<String>>, // http://127.0.0.1:8600 une fois Guilde prêt
    quitte: AtomicBool,
    pieces: AtomicU32,
}

/// Détecte la langue active depuis reglages.yaml (si défini), sinon la locale système, avec repli sur « fr ».
fn langue_active() -> &'static str {
    let var = |n: &str| std::env::var_os(n).map(PathBuf::from).filter(|p| p.is_absolute());
    let mut candidats: Vec<PathBuf> = Vec::new();
    if let Some(d) = var("GUILDE_DONNEES") {
        candidats.push(d);
    }
    if cfg!(windows) {
        if let Some(p) = var("LOCALAPPDATA") {
            candidats.push(p.join("Guilde").join("donnees"));
        }
    } else if let Some(p) = var("XDG_DATA_HOME").or_else(|| var("HOME").map(|h| h.join(".local/share"))) {
        candidats.push(p.join("guilde").join("donnees"));
    }
    candidats.push(dossier().join("donnees"));
    for dir in candidats {
        if let Ok(contenu) = std::fs::read_to_string(dir.join("reglages.yaml")) {
            for ligne in contenu.lines() {
                let l = ligne.trim();
                if let Some(val) = l.strip_prefix("langue:") {
                    let code = val.trim().trim_matches(|c| c == '"' || c == '\'').to_ascii_lowercase();
                    if code.starts_with("en") {
                        return "en";
                    }
                    if code.starts_with("fr") {
                        return "fr";
                    }
                }
            }
        }
    }
    for cle in ["LC_ALL", "LC_MESSAGES", "LANG"] {
        if let Ok(v) = std::env::var(cle) {
            let low = v.trim().to_ascii_lowercase();
            if low.starts_with("en") {
                return "en";
            }
            if low.starts_with("fr") {
                return "fr";
            }
        }
    }
    "fr"
}

/// Là où est la fenêtre. Sous Linux, /usr/bin/flamou est un lien ; sous Windows, suivre les liens donnerait un chemin bizarre (\\?\C:).
fn dossier() -> PathBuf {
    std::env::current_exe().ok().and_then(|p| if cfg!(windows) { Some(p) } else { p.canonicalize().ok().or(Some(p)) }).and_then(|p| p.parent().map(Path::to_path_buf)).unwrap_or_default()
}

/// Même dossier que systeme.dossier_programme() : la désinstallation l'efface avec le reste.
fn profil() -> PathBuf {
    let var = |n: &str| std::env::var_os(n).map(PathBuf::from).filter(|p| p.is_absolute());
    let base = if cfg!(windows) {
        var("LOCALAPPDATA").map(|p| p.join("Guilde"))
    } else {
        var("XDG_DATA_HOME").or_else(|| var("HOME").map(|p| p.join(".local/share"))).map(|p| p.join("guilde"))
    };
    base.unwrap_or_else(std::env::temp_dir).join("fenetre")
}

fn lancer_guilde() -> std::io::Result<Child> {
    let ici = dossier();
    let python = ici.join(if cfg!(windows) { "python/python.exe" } else { "python/bin/python3" });
    let mut c = Command::new(python);
    c.args(["-I", "-X", "utf8", "-m", "guilde", "application"]).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
    if std::env::args().any(|a| a == "--discret") {
        c.arg("--discret"); // aucune page ne s'affiche : que Guilde n'en attende pas
    }
    // AppImage : le fichier lui-même, pas l'endroit provisoire où il est ouvert.
    let application = std::env::var_os("APPIMAGE").map(PathBuf::from).or_else(|| std::env::current_exe().ok()).unwrap_or_default();
    c.env("GUILDE_APPLICATION", application);
    let git = ici.join(if cfg!(windows) { "git/cmd" } else { "git/bin" });
    if git.is_dir() {
        let chemins = std::env::var_os("PATH").unwrap_or_default();
        let tous = std::env::split_paths(&chemins).chain(std::iter::once(git)); // celui du PC d'abord : il a ses réglages et ses comptes
        if let Ok(p) = std::env::join_paths(tous) {
            c.env("PATH", p);
        }
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        c.creation_flags(0x0800_0000); // sans fenêtre noire
    }
    c.spawn()
}

/// Suit Guilde, et le relance quand il le demande (données restaurées ou effacées).
fn suivre(app: AppHandle) {
    let etat = app.state::<Etat>();
    loop {
        let mut p = match lancer_guilde() {
            Ok(p) => p,
            Err(e) => {
                let msg = if langue_active() == "en" {
                    format!("The program is incomplete or blocked ({e}). Please reinstall Flamou.")
                } else {
                    format!("Le programme est incomplet ou bloqué ({e}). Réinstalle Flamou.")
                };
                return panne(&app, &msg, "");
            }
        };
        *etat.entree.lock().unwrap() = p.stdin.take();
        let mut dit = false;
        for ligne in BufReader::new(p.stdout.take().unwrap()).lines().map_while(Result::ok) {
            let Ok(d) = serde_json::from_str::<Value>(&ligne) else { continue };
            dit |= entendre(&app, &d);
        }
        *etat.entree.lock().unwrap() = None; // il a fini de parler : il s'arrête
        let code = p.wait().ok().and_then(|s| s.code());
        *etat.origine.lock().unwrap() = None;
        if etat.quitte.load(Ordering::SeqCst) {
            return finir(&app);
        }
        match code {
            Some(RELANCER) => accueil(&app, Value::Null),
            Some(0) => return finir(&app),
            _ if dit => return,
            _ => {
                let msg = if langue_active() == "en" { "Flamou stopped unexpectedly." } else { "Flamou s'est arrêté sans prévenir." };
                return panne(&app, msg, "");
            }
        }
    }
}

/// Quitte pour de bon. Sous Windows, la boucle des fenêtres n'entend cette demande qu'au prochain dessin à l'écran : sans bureau
/// affiché, il n'y en a jamais et le programme resterait ouvert, invisible. Guilde a déjà fini : rien n'est perdu.
fn finir(app: &AppHandle) {
    app.exit(0);
    std::thread::spawn(|| {
        std::thread::sleep(Duration::from_secs(3));
        std::process::exit(0);
    });
}

/// Un message de Guilde. Vrai : c'était une panne, déjà montrée.
fn entendre(app: &AppHandle, d: &Value) -> bool {
    let etat = app.state::<Etat>();
    if let Some(u) = d["pret"].as_str() {
        if let Ok(u) = Url::parse(u) {
            let origine = u.origin().ascii_serialization();
            *etat.origine.lock().unwrap() = Some(origine.clone());
            // Chemin du jeton local de l'overlay (jamais sa valeur dans les journaux).
            let indice = d["jeton_overlay"].as_str().map(PathBuf::from);
            let a = app.clone();
            let _ = app.run_on_main_thread(move || {
                if let Some(f) = a.get_webview_window(FENETRE) {
                    let _ = f.navigate(u);
                }
                creer_overlay_pc(&a, &origine, indice.as_deref());
            });
        }
    } else if let Some(u) = d["ouvrir"].as_str() {
        if let Ok(u) = Url::parse(u) {
            let a = app.clone();
            let _ = app.run_on_main_thread(move || match a.get_webview_window(FENETRE) {
                Some(f) => {
                    let _ = f.navigate(u);
                    devant(&a);
                }
                None => creer(&a, WebviewUrl::External(u)),
            });
        }
    } else if let Some(v) = d["overlay_pc"].as_bool() {
        regler_overlay_pc(app, v);
    } else if d["montrer"].is_boolean() {
        montrer(app);
    } else if d["deja"].is_boolean() {
        etat.quitte.store(true, Ordering::SeqCst);
    } else if d["desinstallee"].is_boolean() {
        etat.quitte.store(true, Ordering::SeqCst);
        let a = app.clone();
        let _ = app.run_on_main_thread(move || fermer_les_fenetres(&a));
        std::thread::sleep(Duration::from_millis(1500)); // la page a fini d'écrire dans son dossier
        *etat.entree.lock().unwrap() = None;
    } else if let Some(t) = d["erreur"].as_str() {
        panne(app, t, d["journal"].as_str().unwrap_or(""));
        return true;
    }
    false
}

fn dire(app: &AppHandle, d: Value) {
    if let Some(e) = app.state::<Etat>().entree.lock().unwrap().as_mut() {
        let _ = writeln!(e, "{d}").and_then(|_| e.flush());
    }
}

/// Ferme l'entrée de Guilde : il finit proprement, puis « suivre » quitte. Passé vingt secondes, on n'attend plus.
fn quitter(app: &AppHandle) {
    let etat = app.state::<Etat>();
    if etat.quitte.swap(true, Ordering::SeqCst) {
        return;
    }
    fermer_les_fenetres(app);
    if etat.entree.lock().unwrap().take().is_none() {
        return finir(app);
    }
    let a = app.clone();
    std::thread::spawn(move || {
        let debut = Instant::now();
        while debut.elapsed() < Duration::from_secs(20) {
            std::thread::sleep(Duration::from_millis(200));
        }
        finir(&a);
    });
}

// --- fenêtres ---------------------------------------------------------------------------------

fn page(contenu: &Value) -> WebviewUrl {
    let suite = if contenu.is_null() { String::new() } else { format!("#{}", encoder(&contenu.to_string())) };
    WebviewUrl::App(format!("index.html{suite}").into())
}

fn encoder(t: &str) -> String {
    t.bytes().map(|o| if o.is_ascii_alphanumeric() { (o as char).to_string() } else { format!("%{o:02X}") }).collect()
}

/// La page « Flamou se réveille… », ou celle d'une panne. Une fenêtre neuve : Guilde n'est pas là pour en servir une autre.
fn accueil(app: &AppHandle, contenu: Value) {
    let a = app.clone();
    let _ = app.run_on_main_thread(move || {
        let ouverte = a.get_webview_window(FENETRE);
        if ouverte.is_none() && contenu.is_null() {
            return; // relancé en silence, sans fenêtre
        }
        if let Some(f) = ouverte {
            let _ = f.destroy();
        }
        let b = a.clone();
        std::thread::spawn(move || {
            // le nom de la fenêtre se libère au tour suivant
            std::thread::sleep(Duration::from_millis(150));
            let c = b.clone();
            let _ = b.run_on_main_thread(move || creer(&c, page(&contenu)));
        });
    });
}

fn panne(app: &AppHandle, texte: &str, journal: &str) {
    accueil(app, json!({"erreur": texte, "journal": journal, "langue": langue_active()}));
}

fn devant(app: &AppHandle) {
    if let Some(f) = app.get_webview_window(FENETRE) {
        let _ = f.unminimize();
        let _ = f.show();
        let _ = f.set_focus();
    }
}

/// Depuis l'icône, ou une seconde ouverture. Fenêtre fermée : Guilde donne une adresse neuve, valable une fois.
fn montrer(app: &AppHandle) {
    let a = app.clone();
    let _ = app.run_on_main_thread(move || {
        if a.get_webview_window(FENETRE).is_some() {
            devant(&a);
        } else if let Some(orig) = a.state::<Etat>().origine.lock().unwrap().clone() {
            if a.state::<Etat>().entree.lock().unwrap().is_some() {
                dire(&a, json!({"ouvrir": true}));
            } else if let Ok(u) = Url::parse(&orig) {
                creer(&a, WebviewUrl::External(u));
            }
        } else {
            creer(&a, page(&json!({"langue": langue_active()}))); // il se réveille encore : « prêt » fera la suite
        }
    });
}

fn fermer_les_fenetres(app: &AppHandle) {
    for (_, f) in app.webview_windows() {
        let _ = f.destroy();
    }
}

/// Où la page a le droit d'aller. Tout le reste s'ouvre ailleurs, ou pas du tout.
fn permis(app: &AppHandle, u: &Url) -> bool {
    if matches!(u.scheme(), "tauri" | "about" | "blob") || u.host_str() == Some("tauri.localhost") {
        return true;
    }
    if u.host_str() == Some("flamou.invalid") {
        match u.path() {
            "/reessayer" => {
                let a = app.clone();
                accueil(app, json!({}));
                std::thread::spawn(move || suivre(a));
            }
            _ => quitter(app),
        }
        return false;
    }
    if app.state::<Etat>().origine.lock().unwrap().as_deref() == Some(u.origin().ascii_serialization().as_str()) {
        return true;
    }
    dire(app, json!({"lien": u.as_str()}));
    false
}

/// Fenêtre transparente plein écran (click-through) qui affiche l'avatar 3D d'un agent
/// lorsqu'il contrôle le PC, même par-dessus d'autres applications.
/// Le jeton local de l'overlay (<donnees>/overlay.jeton) : d'abord le chemin donné par Guilde dans « pret »,
/// sinon les dossiers de données habituels. Absent : None, et l'overlay garde l'accès par cookie.
fn jeton_overlay(indice: Option<&Path>) -> Option<String> {
    let var = |n: &str| std::env::var_os(n).map(PathBuf::from).filter(|p| p.is_absolute());
    let mut candidats: Vec<PathBuf> = Vec::new();
    if let Some(i) = indice {
        candidats.push(i.to_path_buf());
    }
    if let Some(d) = var("GUILDE_DONNEES") {
        candidats.push(d.join("overlay.jeton"));
    }
    candidats.push(PathBuf::from("donnees").join("overlay.jeton"));
    candidats.push(dossier().join("donnees").join("overlay.jeton"));
    if cfg!(windows) {
        if let Some(l) = var("LOCALAPPDATA") {
            candidats.push(l.join("Guilde").join("overlay.jeton"));
            candidats.push(l.join("Guilde").join("donnees").join("overlay.jeton"));
        }
    } else {
        let base = var("XDG_DATA_HOME").or_else(|| var("HOME").map(|h| h.join(".local/share")));
        if let Some(b) = base {
            candidats.push(b.join("guilde").join("overlay.jeton"));
            candidats.push(b.join("guilde").join("donnees").join("overlay.jeton"));
        }
    }
    candidats.into_iter().find_map(|c| std::fs::read_to_string(c).ok().map(|s| s.trim().to_string()).filter(|s| !s.is_empty()))
}

fn creer_overlay_pc(app: &AppHandle, origine: &str, indice: Option<&Path>) {
    if app.get_webview_window(OVERLAY_PC).is_some() {
        return;
    }
    let requete = std::env::var("FLAMOU_OVERLAY_QUERY").ok().filter(|s| !s.is_empty());
    let cible = match requete {
        Some(q) => format!("{origine}/s/overlay-pc.html?{q}"),
        None => format!("{origine}/s/overlay-pc.html"),
    };
    let Ok(mut url) = Url::parse(&cible) else { return };
    if let Some(j) = jeton_overlay(indice) {
        url.query_pairs_mut().append_pair("overlay", &j);
    }
    let (pos_x, pos_y, largeur, hauteur) = app.primary_monitor().ok().flatten().map(|m| {
        let z = m.work_area();
        let s = m.scale_factor();
        let p = z.position.to_logical::<f64>(s);
        let d = z.size.to_logical::<f64>(s);
        (p.x, p.y, d.width, d.height)
    }).unwrap_or((0.0, 0.0, 1280.0, 720.0));
    let a = app.clone();
    let f = WebviewWindowBuilder::new(app, OVERLAY_PC, WebviewUrl::External(url))
        .title("flamou-overlay:repos")
        .transparent(true)
        .background_color(tauri::window::Color(0, 0, 0, 0))
        .decorations(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .focused(false)
        .shadow(false)
        .visible(false)
        .resizable(false)
        .inner_size(largeur, hauteur)
        .position(pos_x, pos_y)
        .data_directory(profil())
        .on_navigation(move |u| permis(&a, u))
        .on_document_title_changed(|f, titre| {
            if titre == "flamou-overlay:actif" {
                let _ = f.set_always_on_top(true);
                let _ = f.show();
                // Sous GTK/X11, la forme d'entrée (click-through) doit être appliquée après show().
                let _ = f.set_ignore_cursor_events(true);
            } else if titre == "flamou-overlay:repos" {
                let _ = f.hide();
            }
        });
    if let Err(e) = f.build() {
        eprintln!("overlay PC impossible : {e}");
    }
}

fn regler_overlay_pc(app: &AppHandle, visible: bool) {
    let a = app.clone();
    let _ = app.run_on_main_thread(move || {
        if let Some(f) = a.get_webview_window(OVERLAY_PC) {
            if visible {
                let _ = f.set_always_on_top(true);
                let _ = f.show();
                let _ = f.set_ignore_cursor_events(true);
            } else {
                let _ = f.hide();
            }
        }
    });
}

fn creer(app: &AppHandle, url: WebviewUrl) {
    fenetre(app, FENETRE, url, 1280.0, 840.0);
}

fn fenetre(app: &AppHandle, nom: &str, url: WebviewUrl, largeur: f64, hauteur: f64) {
    let (a, b) = (app.clone(), app.clone());
    // Petit écran (portable, ou texte agrandi) : la fenêtre le remplit au lieu d'en déborder.
    let deborde = app.primary_monitor().ok().flatten().is_some_and(|m| {
        let ecran = m.size().to_logical::<f64>(m.scale_factor());
        ecran.width < largeur + 40.0 || ecran.height < hauteur + 90.0
    });
    let f = WebviewWindowBuilder::new(app, nom, url)
        .title("Flamou")
        .inner_size(largeur, hauteur)
        .maximized(deborde)
        .min_inner_size(380.0, 560.0)
        .center()
        .background_color(tauri::window::Color(23, 17, 13, 255))
        .zoom_hotkeys_enabled(true)
        .data_directory(profil())
        .on_navigation(move |u| permis(&a, u))
        .on_new_window(move |u, _| {
            // Une photo ou un fichier de Guilde : sa propre fenêtre. Un site : le navigateur (permis() s'en charge).
            if permis(&b, &u) && matches!(u.scheme(), "http" | "https") {
                let n = b.state::<Etat>().pieces.fetch_add(1, Ordering::SeqCst);
                let c = b.clone();
                let _ = b.run_on_main_thread(move || fenetre(&c, &format!("piece-{n}"), WebviewUrl::External(u), 900.0, 700.0));
            }
            NewWindowResponse::Deny
        });
    let f = {
        // Ni WebKitGTK ni WebView2 n'annoncent la fin d'un téléchargement ici : le fichier va dans « Téléchargements », et son dossier s'ouvre.
        use tauri::webview::DownloadEvent;
        let c = app.clone();
        f.on_download(move |_, e| {
            match e {
                DownloadEvent::Requested { destination, .. } => {
                    let nom = destination.file_name().map(PathBuf::from).unwrap_or_else(|| "flamou".into());
                    if let Ok(d) = c.path().download_dir() {
                        let _ = std::fs::create_dir_all(&d);
                        *destination = libre(&d, &nom);
                    }
                }
                DownloadEvent::Finished { path: Some(p), success: true, .. } => dire(&c, json!({"fichier": p})),
                _ => {}
            }
            true
        })
    };
    if let Err(e) = f.build() {
        eprintln!("fenêtre impossible : {e}");
    }
}

fn libre(d: &Path, nom: &Path) -> PathBuf {
    let (base, ext) = (nom.file_stem().unwrap_or_default().to_string_lossy(), nom.extension().map(|e| format!(".{}", e.to_string_lossy())).unwrap_or_default());
    (0..1000).map(|n| d.join(if n == 0 { format!("{base}{ext}") } else { format!("{base} ({n}){ext}") })).find(|p| !p.exists()).unwrap_or_else(|| d.join(nom))
}

/// L'icône près de l'horloge. Certains bureaux Linux n'en ont pas : Flamou marche sans, et se rouvre depuis le menu.
fn icone(app: &AppHandle) -> tauri::Result<()> {
    let en = langue_active() == "en";
    let ouvrir = MenuItem::with_id(app, "ouvrir", if en { "Open Flamou" } else { "Ouvrir Flamou" }, true, None::<&str>)?;
    let fin = MenuItem::with_id(app, "quitter", if en { "Quit Flamou" } else { "Quitter Flamou" }, true, None::<&str>)?;
    let mut t = TrayIconBuilder::with_id("flamou")
        .tooltip("Flamou")
        .menu(&Menu::with_items(app, &[&ouvrir, &fin])?)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, e| match e.id().as_ref() {
            "ouvrir" => montrer(app),
            _ => quitter(app),
        })
        .on_tray_icon_event(|t, e| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = e {
                montrer(t.app_handle());
            }
        });
    if let Some(i) = app.default_window_icon() {
        t = t.icon(i.clone());
    }
    t.build(app).map(|_| ())
}

fn url_externe() -> Option<String> {
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        if a == "--url" {
            return args.next();
        }
        if let Some(u) = a.strip_prefix("--url=") {
            return Some(u.to_string());
        }
    }
    std::env::var("FLAMOU_URL").ok().filter(|s| !s.is_empty())
}

fn main() {
    // Le pilote NVIDIA et l'affichage accéléré de WebKitGTK donnent souvent une fenêtre vide.
    #[cfg(target_os = "linux")]
    {
        if Path::new("/proc/driver/nvidia/version").exists() && std::env::var_os("WEBKIT_DISABLE_DMABUF_RENDERER").is_none() {
            std::env::set_var("WEBKIT_DISABLE_DMABUF_RENDERER", "1");
        }
        // Sur GNOME Wayland, Wayland bloque always_on_top et position(0,0) ; XWayland (GDK_BACKEND=x11)
        // permet à la fenêtre overlay-pc d'être réellement transparente, au-dessus de tout et click-through.
        if std::env::var_os("GDK_BACKEND").is_none() && std::env::var_os("DISPLAY").is_some() {
            std::env::set_var("GDK_BACKEND", "x11");
        }
    }
    let discret = std::env::args().any(|a| a == "--discret");
    let overlay_seul = std::env::args().any(|a| a == "--overlay-seul");
    let externe = url_externe();
    tauri::Builder::default()
        .manage(Etat::default())
        .setup(move |app| {
            let app = app.handle().clone();
            // La bibliothèque des icônes peut manquer sous Linux, et elle s'arrête alors net.
            if std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| icone(&app))).map_or(true, |r| r.is_err()) {
                eprintln!("pas d'icône près de l'horloge sur ce bureau");
            }
            if let Some(ref cible) = externe {
                if let Ok(u) = Url::parse(cible) {
                    let origine = u.origin().ascii_serialization();
                    *app.state::<Etat>().origine.lock().unwrap() = Some(origine.clone());
                    if !discret && !overlay_seul {
                        creer(&app, WebviewUrl::External(u));
                    }
                    creer_overlay_pc(&app, &origine, None);
                }
            } else {
                if !discret {
                    creer(&app, page(&json!({"langue": langue_active()})));
                }
                std::thread::spawn(move || suivre(app));
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .unwrap_or_else(|e| panic!("{}: {e}", if langue_active() == "en" { "Flamou cannot open a window" } else { "Flamou ne peut pas ouvrir de fenêtre" }))
        .run(|app, e| {
            // Fermer la fenêtre laisse Guilde travailler ; seul « Quitter » l'arrête.
            if let RunEvent::ExitRequested { code: None, api, .. } = e {
                if !app.state::<Etat>().quitte.load(Ordering::SeqCst) {
                    api.prevent_exit();
                }
            }
        });
}

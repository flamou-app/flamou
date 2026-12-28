//! « Montre-moi » : le raccourci fige l'écran, une fenêtre plein écran sert à entourer une zone et à poser une question, puis un petit
//! panneau accompagne le guide. Tout se décide dans guilde/montre.py ; la page est guilde/web/statique/montre.* ; docs/MONTRE.md explique.
//!
//! L'image est prise avant d'ouvrir quoi que ce soit : un menu déroulant ouvert s'y voit encore. L'avatar répond dans une troisième, en bas à droite, pendant que
//! l'écran est libre. Elles n'existent que le temps de servir. Comme la barre, la page n'a aucun droit sur l'ordinateur : elle parle par son titre, et n'obtient que `ordre()`.

use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use serde_json::{json, Value};
use tauri::{AppHandle, LogicalPosition, LogicalSize, Manager, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

use crate::barre::{conversation, demander, donner_un_code, plus_tard, prendre_le_clavier, servi, Appui, Quoi};
use crate::{encoder, permis, profil, Etat};

const CHOIX: &str = "montre";
const PANNEAU: &str = "montre-panneau";
const BULLE: &str = "montre-bulle";
const BULLE_L: f64 = 480.0;
const LARGEUR: f64 = 400.0;
const HAUTEUR: f64 = 190.0;
const MARGE: f64 = 14.0;

static OCCUPE: AtomicBool = AtomicBool::new(false); // une capture à la fois : GNOME peut être en train de demander son accord

/// Le raccourci. Pendant un guide, Guilde le lit comme « C'est fait » : aucune fenêtre ne s'ouvre et le menu en cours reste ouvert.
pub fn appuyer(app: &AppHandle, appui: Appui) {
    servi(app, Quoi::Montre);
    if let Some(f) = app.get_webview_window(CHOIX) {
        revenir(app);
        let _ = f.destroy();
        return;
    }
    if OCCUPE.swap(true, Ordering::SeqCst) {
        return;
    }
    // La bulle de la question d'avant ne doit pas se voir sur l'image ; elle revient si l'on renonce.
    let bulle = app.get_webview_window(BULLE).map(|f| f.hide().is_ok()).unwrap_or(false);
    let a = app.clone();
    std::thread::spawn(move || {
        if bulle {
            std::thread::sleep(Duration::from_millis(250));
        }
        let d = demander(&a, "/api/montre/capturer", &json!({}), Duration::from_secs(100)).unwrap_or(Value::Null);
        let b = a.clone();
        let _ = a.run_on_main_thread(move || {
            OCCUPE.store(false, Ordering::SeqCst);
            if d["guide"].as_bool() != Some(true) {
                choisir(&b, &d, appui);
            } else {
                revenir(&b);
            }
        });
    });
}

fn page<'a>(app: &'a AppHandle, nom: &str, requete: &[(&str, &str)]) -> Option<WebviewWindowBuilder<'a, tauri::Wry, AppHandle>> {
    let origine = app.state::<Etat>().origine.lock().unwrap().clone()?;
    let mut url = Url::parse(&format!("{origine}/s/montre.html")).ok()?;
    url.query_pairs_mut().extend_pairs(requete);
    let a = app.clone();
    Some(WebviewWindowBuilder::new(app, nom, WebviewUrl::External(url))
        .title("Flamou")
        .decorations(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .shadow(false)
        .visible(false)
        .data_directory(profil()) // le même que les autres fenêtres : appairée une fois, elle l'est aussi
        .on_navigation(move |u| permis(&a, u))
        .on_new_window(|_, _| tauri::webview::NewWindowResponse::Deny))
}

/// L'écran figé, en grand. La fenêtre reste cachée jusqu'à ce que l'image soit dessinée : pas d'éclair blanc.
fn choisir(app: &AppHandle, d: &Value, appui: Appui) {
    let (id, erreur) = (d["id"].as_str().unwrap_or_default(), d["erreur"].as_str().unwrap_or_default());
    let Some(p) = page(app, CHOIX, &[("id", id), ("erreur", erreur)]) else { return };
    let (x, y, l, h) = ecran(app, false);
    let appui = std::sync::Mutex::new(appui);
    let f = p.background_color(tauri::window::Color(10, 14, 24, 255)).inner_size(l, h).position(x, y)
        .on_document_title_changed(move |f, titre| {
            if let Some((quoi, _)) = lu(&titre) {
                match quoi {
                    "prete" => {
                        let _ = f.show();
                        let _ = f.set_fullscreen(true);
                        prendre_le_clavier(&f, appui.lock().unwrap().take());
                    }
                    "fermer" => {
                        revenir(f.app_handle());
                        let _ = f.destroy();
                    }
                    "bulle" => plus_tard(&f.app_handle().clone(), move |app| {
                        let _ = f.destroy();
                        bulle(app);
                    }),
                    "guide" => plus_tard(&f.app_handle().clone(), move |app| {
                        let _ = f.destroy();
                        if let Some(b) = app.get_webview_window(BULLE) {
                            let _ = b.destroy();
                        }
                        panneau(app);
                    }),
                    "code" => donner_un_code(f.app_handle(), CHOIX, "flamouMontre"),
                    _ => {}
                }
            }
        })
        .build();
    if let Err(e) = f {
        eprintln!("« Montre-moi » impossible : {e}");
    }
}

fn revenir(app: &AppHandle) {
    if let Some(f) = app.get_webview_window(BULLE) {
        let _ = f.show();
    }
}

/// L'avatar qui répond. Il ne prend pas le clavier en s'ouvrant : on continue ce qu'on faisait. Un clic sur lui le donne.
fn bulle(app: &AppHandle) {
    if let Some(f) = app.get_webview_window(BULLE) {
        let _ = f.eval("location.reload()"); // une nouvelle question : la même fenêtre repart de zéro
        return;
    }
    let Some(p) = page(app, BULLE, &[("forme", "bulle")]) else { return };
    let f = p.transparent(true).background_color(tauri::window::Color(0, 0, 0, 0)).focused(false).inner_size(BULLE_L, hauteur_bulle(app))
        .on_document_title_changed(|f, titre| {
            if let Some((quoi, suite)) = lu(&titre) {
                match quoi {
                    // « place:largeur,hauteur|x,y,l,h;… » : la taille du dessin, puis ce qui y prend la souris (la bulle et l'avatar)
                    "place" => {
                        let (taille, zones) = suite.split_once('|').unwrap_or((suite, ""));
                        poser(&f, taille, zones);
                    }
                    "clavier" => { let _ = f.set_focus(); }
                    "fermer" => { let _ = f.destroy(); }
                    "fil" => {
                        let chemin = format!("/#/fil/{}", encoder(suite));
                        plus_tard(&f.app_handle().clone(), move |app| {
                            let _ = f.destroy();
                            conversation(app, &chemin);
                        });
                    }
                    "code" => donner_un_code(f.app_handle(), BULLE, "flamouMontre"),
                    _ => {}
                }
            }
        })
        .build();
    if let Err(e) = f {
        eprintln!("bulle de l'avatar impossible : {e}");
    }
}

/// Le panneau du guide, dans un coin. Il ne prend pas le clavier en s'ouvrant : l'application guidée le garde.
fn panneau(app: &AppHandle) {
    if app.get_webview_window(PANNEAU).is_some() {
        return;
    }
    let Some(p) = page(app, PANNEAU, &[("forme", "panneau")]) else { return };
    let f = p.transparent(true).background_color(tauri::window::Color(0, 0, 0, 0)).focused(false).inner_size(LARGEUR, HAUTEUR)
        .on_document_title_changed(|f, titre| {
            if let Some((quoi, suite)) = lu(&titre) {
                match quoi {
                    // « place:hauteur-haut » ou « place:hauteur-bas » : le panneau change de coin quand il couvre le bouton à montrer
                    "place" => {
                        let (h, coin) = suite.split_once('-').unwrap_or((suite, "bas"));
                        placer(&f, h.parse().unwrap_or(HAUTEUR), coin == "haut");
                        let _ = f.show();
                        let _ = f.set_always_on_top(true);
                    }
                    "fermer" => { let _ = f.destroy(); }
                    "code" => donner_un_code(f.app_handle(), PANNEAU, "flamouMontre"),
                    _ => {}
                }
            }
        })
        .build();
    if let Err(e) = f {
        eprintln!("panneau du guide impossible : {e}");
    }
}

/// « flamou-montre:numéro:ordre:suite » : le numéro rend chaque titre différent du précédent.
fn lu(titre: &str) -> Option<(&str, &str)> {
    let mut m = titre.strip_prefix("flamou-montre:")?.splitn(3, ':').skip(1);
    Some((m.next().unwrap_or(""), m.next().unwrap_or("")))
}

/// L'écran principal : en entier, ou sans la barre du haut et le dock.
fn ecran(app: &AppHandle, libre: bool) -> (f64, f64, f64, f64) {
    app.primary_monitor().ok().flatten().map_or((0.0, 0.0, 1280.0, 720.0), |m| {
        let s = m.scale_factor();
        let (p, d) = if libre { (m.work_area().position, m.work_area().size) } else { (*m.position(), *m.size()) };
        let (p, d) = (p.to_logical::<f64>(s), d.to_logical::<f64>(s));
        (p.x, p.y, d.width, d.height)
    })
}

fn placer(f: &WebviewWindow, hauteur: f64, haut: bool) {
    let (x, y, l, h) = ecran(f.app_handle(), true);
    let hauteur = hauteur.clamp(80.0, 460.0);
    let _ = f.set_size(LogicalSize::new(LARGEUR, hauteur));
    let _ = f.set_position(LogicalPosition::new(x + l - LARGEUR - MARGE, if haut { y + MARGE } else { y + h - hauteur - MARGE }));
}

/// Sa taille définitive dès sa création : agrandie ensuite, WebKitGTK y laissait des morceaux noirs.
fn hauteur_bulle(app: &AppHandle) -> f64 {
    if cfg!(target_os = "linux") { (ecran(app, true).3 * 0.8).round() } else { 200.0 }
}

/// La bulle, dans le coin. Sous Linux, une fenêtre qui change de taille se décale et saute : elle garde la sienne, et le vide laisse
/// passer les clics. Ailleurs, elle a la taille du dessin.
#[cfg(target_os = "linux")]
fn poser(f: &WebviewWindow, _taille: &str, zones: &str) {
    use gtk::{cairo, prelude::*};
    use std::sync::atomic::AtomicU32;
    static TOUR: AtomicU32 = AtomicU32::new(0);
    if !f.is_visible().unwrap_or(false) {
        let (x, y, l, h) = ecran(f.app_handle(), true);
        let haut = hauteur_bulle(f.app_handle());
        let _ = f.set_size(LogicalSize::new(BULLE_L, haut));
        let _ = f.set_position(LogicalPosition::new(x + l - BULLE_L - MARGE, y + h - haut));
        let _ = f.show();
        let _ = f.set_always_on_top(true);
    }
    let liste: Vec<cairo::RectangleInt> = zones.split(';').filter_map(|z| {
        let n: Vec<i32> = z.split(',').filter_map(|v| v.parse().ok()).collect();
        matches!(n[..], [_, _, l, h] if l > 0 && h > 0).then(|| cairo::RectangleInt::new(n[0], n[1], n[2], n[3]))
    }).take(4).collect();
    let (tour, f) = (TOUR.fetch_add(1, Ordering::SeqCst) + 1, f.clone());
    // Après les demandes de Tauri, appliquées dans sa boucle ; seule la dernière compte.
    gtk::glib::timeout_add_local_once(Duration::from_millis(80), move || {
        if let (true, Ok(g)) = (TOUR.load(Ordering::SeqCst) == tour, f.gtk_window()) {
            g.input_shape_combine_region(Some(&cairo::Region::create_rectangles(&liste)));
        }
    });
}

#[cfg(not(target_os = "linux"))]
fn poser(f: &WebviewWindow, taille: &str, zones: &str) {
    static TOUR: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
    let (x, y, l, h) = ecran(f.app_handle(), true);
    let (largeur, hauteur) = taille.split_once(',').unwrap_or(("480", "200"));
    let largeur = largeur.parse().unwrap_or(BULLE_L).clamp(100.0, BULLE_L);
    let hauteur = hauteur.parse().unwrap_or(200.0_f64).clamp(80.0, (h * 0.8).max(80.0));
    let _ = f.set_size(LogicalSize::new(largeur, hauteur));
    let _ = f.set_position(LogicalPosition::new(x + l - largeur - MARGE, y + h - hauteur));
    let _ = f.show();
    let _ = f.set_always_on_top(true);
    let liste: Vec<_> = zones.split(';').filter_map(|z| {
        let n: Vec<i32> = z.split(',').filter_map(|v| v.parse().ok()).collect();
        matches!(n[..], [_, _, l, h] if l > 0 && h > 0).then(|| (n[0], n[1], n[2], n[3]))
    }).take(4).collect();
    if !liste.is_empty() {
        let _ = f.set_ignore_cursor_events(true);
        crate::suivre_la_souris(f, liste, &TOUR, true);
    }
}

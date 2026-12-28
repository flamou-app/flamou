//! Windows : le « 1 » sur l'icône, quand une réponse finie t'attend (guilde/web/pastille.py compte). Dessiné ici, sur le bouton de la
//! barre des tâches et, fenêtre fermée, sur l'icône près de l'horloge. Sous Linux, Guilde parle lui-même au dock.

use std::sync::atomic::{AtomicU32, Ordering};
use std::time::Duration;

use tauri::image::Image;
#[cfg(windows)]
use tauri::Manager;
use tauri::AppHandle;

use crate::langue_active;

static NOMBRE: AtomicU32 = AtomicU32::new(0);

pub fn regler(app: &AppHandle, n: u32) {
    if NOMBRE.swap(n, Ordering::SeqCst) != n {
        montrer(app);
    }
}

/// Une fenêtre neuve n'a son bouton dans la barre des tâches qu'un instant après.
pub fn fenetre_neuve(app: &AppHandle) {
    let a = app.clone();
    std::thread::spawn(move || {
        for attente in [600, 2400] {
            std::thread::sleep(Duration::from_millis(attente));
            let b = a.clone();
            let _ = a.run_on_main_thread(move || montrer(&b));
        }
    });
}

fn montrer(app: &AppHandle) {
    let n = NOMBRE.load(Ordering::SeqCst);
    #[cfg(windows)]
    if let Some(f) = app.get_webview_window(crate::FENETRE) {
        let _ = f.set_overlay_icon((n > 0).then(|| Image::new_owned(rond(n, 32), 32, 32)));
    }
    let Some(t) = app.tray_by_id("flamou") else { return };
    if let Some(i) = app.default_window_icon() {
        let _ = t.set_icon(Some(if n == 0 { i.clone() } else { Image::new_owned(sur_icone(i.rgba(), i.width(), i.height(), n), i.width(), i.height()) }));
    }
    let _ = t.set_tooltip(Some(match (n, langue_active()) {
        (0, _) => "Flamou".to_string(),
        (1, "en") => "Flamou · 1 answer is waiting".into(),
        (_, "en") => format!("Flamou · {n} answers are waiting"),
        (1, _) => "Flamou · 1 réponse t'attend".into(),
        _ => format!("Flamou · {n} réponses t'attendent"),
    }));
}

/// Chiffres de 3 × 5 points, une ligne par octet. Le dernier est « + ».
const CHIFFRES: [[u8; 5]; 11] = [
    [7, 5, 5, 5, 7], [2, 6, 2, 2, 7], [7, 1, 7, 4, 7], [7, 1, 7, 1, 7], [5, 5, 7, 1, 1], [7, 4, 7, 1, 7], [7, 4, 7, 5, 7], [7, 1, 1, 1, 1],
    [7, 5, 7, 5, 7], [7, 5, 7, 1, 7], [0, 2, 7, 2, 0],
];

/// Un rond rouge avec le nombre en blanc (« 9+ » au-delà de neuf), en RVBA.
fn rond(n: u32, cote: u32) -> Vec<u8> {
    let signes: Vec<usize> = if n > 9 { vec![9, 10] } else { vec![n as usize] };
    let c = cote as f32;
    let point = if signes.len() == 1 { c / 8.0 } else { c / 10.0 };
    let large = point * (signes.len() as f32 * 4.0 - 1.0);
    let (x0, y0) = ((c - large) / 2.0, (c - point * 5.0) / 2.0);
    let mut image = Vec::with_capacity((cote * cote * 4) as usize);
    for y in 0..cote {
        for x in 0..cote {
            let (mut dedans, mut blanc) = (0u32, 0u32);
            for s in 0..16 {
                // seize points par pixel : des bords lisses
                let (px, py) = (x as f32 + ((s % 4) as f32 + 0.5) / 4.0, y as f32 + ((s / 4) as f32 + 0.5) / 4.0);
                if (px - c / 2.0).hypot(py - c / 2.0) > c / 2.0 {
                    continue;
                }
                dedans += 1;
                let (gx, gy) = ((px - x0) / point, (py - y0) / point);
                if gx >= 0.0 && (0.0..5.0).contains(&gy) {
                    let (signe, colonne) = (gx as usize / 4, gx as usize % 4);
                    if signe < signes.len() && colonne < 3 && CHIFFRES[signes[signe]][gy as usize] >> (2 - colonne) & 1 == 1 {
                        blanc += 1;
                    }
                }
            }
            let melange = |fond: u32| if dedans == 0 { 0 } else { ((fond * (dedans - blanc) + 255 * blanc) / dedans) as u8 };
            image.extend([melange(214), melange(48), melange(38), (dedans * 255 / 16) as u8]);
        }
    }
    image
}

fn sur_icone(icone: &[u8], l: u32, h: u32, n: u32) -> Vec<u8> {
    let mut image = icone.to_vec();
    let cote = (l.min(h) * 5 / 8).max(1);
    let r = rond(n, cote);
    for y in 0..cote {
        for x in 0..cote {
            let (de, vers) = (((y * cote + x) * 4) as usize, (((h - cote + y) * l + l - cote + x) * 4) as usize);
            let a = r[de + 3] as u32;
            for k in 0..3 {
                image[vers + k] = ((r[de + k] as u32 * a + image[vers + k] as u32 * (255 - a)) / 255) as u8;
            }
            image[vers + 3] = image[vers + 3].max(a as u8);
        }
    }
    image
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn le_nombre_est_lisible_au_milieu_du_rond() {
        let blancs = |n| rond(n, 32).chunks(4).filter(|p| p[0] == 255 && p[1] == 255 && p[3] == 255).count();
        assert_eq!(rond(1, 32).len(), 32 * 32 * 4);
        assert_eq!(rond(1, 32)[3], 0, "le coin reste transparent");
        assert!(blancs(8) > blancs(1) && blancs(1) > 60 && blancs(42) > 100);
        let sur = sur_icone(&[0; 64 * 64 * 4], 64, 64, 3);
        assert_eq!((sur[3], sur[(63 - 20) * 64 * 4 + 44 * 4 + 3]), (0, 255));
    }
}

// Internationalisation (i18n) légère et sans dépendance pour l'interface Flamou.
export const LANGUES_SUPPORTEES = ["fr", "en"];
export const NOMS_LANGUES = { fr: "Français", en: "English" };
const CLE_STOCKAGE = "flamou.langue";

let _langue = "fr";
const _catalogues = {};
const _ecouteurs = new Set();

export function normaliserLangue(code) {
  if (!code || typeof code !== "string") return "fr";
  const base = code.trim().toLowerCase().replace("_", "-").split("-")[0];
  return LANGUES_SUPPORTEES.includes(base) ? base : "fr";
}

export function langueValide(code) {
  if (!code || typeof code !== "string") return null;
  const base = code.trim().toLowerCase().replace("_", "-").split("-")[0];
  return LANGUES_SUPPORTEES.includes(base) ? base : null;
}

/** Une taille écrite en français (« 5,4 Go », « 820 Mo ») dans la langue active (« 5.4 GB », « 820 MB »). */
export function unites(texte) {
  return langueActuelle() === "fr" ? texte : String(texte).replace(/(\d),(\d)/g, "$1.$2").replace(/([GMK])o\b/g, "$1B").replace(/(\d) o\b/g, "$1 B");
}

export function langueActuelle() {
  return _langue;
}

export function langueLocale() {
  return _langue === "en" ? "en-US" : "fr-FR";
}

export function onChangementLangue(fn) {
  _ecouteurs.add(fn);
  return () => _ecouteurs.delete(fn);
}

async function _chargerCatalogue(lang) {
  const code = normaliserLangue(lang);
  if (_catalogues[code]) return _catalogues[code];
  try {
    const r = await fetch("/locales/" + code + ".json", { cache: "no-cache" });
    if (r.ok) {
      const d = await r.json();
      if (d && typeof d === "object") {
        _catalogues[code] = d;
        return d;
      }
    }
  } catch { /* repli silencieux */ }
  _catalogues[code] = {};
  return _catalogues[code];
}

export function t(cle, defautOuParams = null, params = null) {
  let defaut = null;
  let vars = params;
  if (typeof defautOuParams === "string") {
    defaut = defautOuParams;
  } else if (defautOuParams && typeof defautOuParams === "object") {
    vars = defautOuParams;
  }
  let texte = _catalogues[_langue]?.[cle];
  if (texte === undefined || texte === "") texte = _catalogues.en?.[cle];
  if (texte === undefined || texte === "") texte = _catalogues.fr?.[cle];
  if (texte === undefined || texte === "") texte = defaut ?? cle;
  if (vars && typeof vars === "object") {
    texte = String(texte).replace(/\{([a-zA-Z0-9_]+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
  }
  return texte;
}

// Le même, pour les endroits où « t » désigne déjà autre chose (une tâche, un type…).
export const trad = t;

export function traduireDOM(racine = document) {
  if (!racine) return;
  const appliquer = (el) => {
    if (el.dataset.i18n) el.textContent = t(el.dataset.i18n);
    if (el.dataset.i18nPlaceholder) el.setAttribute("placeholder", t(el.dataset.i18nPlaceholder));
    if (el.dataset.i18nTitle) el.setAttribute("title", t(el.dataset.i18nTitle));
    if (el.dataset.i18nAriaLabel) el.setAttribute("aria-label", t(el.dataset.i18nAriaLabel));
  };
  if (racine instanceof Element) appliquer(racine);
  racine.querySelectorAll("[data-i18n],[data-i18n-placeholder],[data-i18n-title],[data-i18n-aria-label]").forEach(appliquer);
  const marqueLien = racine.querySelector?.("#cote .marque > a");
  if (marqueLien) marqueLien.setAttribute("title", t("nav.campement_titre", "Le campement"));
}

export async function chargerLangue(lang, { memoriser = true, notifier = true } = {}) {
  const code = normaliserLangue(lang);
  await _chargerCatalogue(code);
  if (code !== "fr" && !_catalogues.fr) await _chargerCatalogue("fr");
  const change = _langue !== code;
  _langue = code;
  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.lang = code;
  }
  if (memoriser) {
    try { localStorage.setItem(CLE_STOCKAGE, code); } catch { /* stockage indisponible */ }
  }
  if (typeof document !== "undefined") traduireDOM(document);
  if (notifier && change) {
    for (const fn of _ecouteurs) {
      try { fn(code); } catch { /* ignore */ }
    }
  }
  return code;
}

export function detecterLangueInitiale(langueServeurDefinie = null) {
  // la langue enregistrée sur le PC, écrite par le serveur dans la page, passe avant celle de ce navigateur
  const s = langueValide(langueServeurDefinie) || (typeof document !== "undefined" ? langueValide(document.documentElement?.dataset?.langue) : null);
  if (s) return s;
  try {
    const loc = langueValide(localStorage.getItem(CLE_STOCKAGE));
    if (loc) return loc;
  } catch { /* ignore */ }
  if (typeof navigator !== "undefined") {
    const langs = Array.isArray(navigator.languages) && navigator.languages.length ? navigator.languages : [navigator.language];
    for (const l of langs) {
      const v = langueValide(l);
      if (v) return v;
    }
  }
  return "fr";
}

export async function initI18n(langueServeurDefinie = null) {
  const code = detecterLangueInitiale(langueServeurDefinie);
  return chargerLangue(code, { memoriser: false, notifier: false });
}

// Change la langue pour de bon. La page se recharge : les textes posés au chargement des modules sont alors tous dans la bonne langue.
export async function definirLangue(lang, { synchroniserServeur = true, recharger = true } = {}) {
  const code = langueValide(lang);
  if (!code) throw new Error(t("langue.invalide"));
  await chargerLangue(code, { memoriser: true, notifier: true });
  if (synchroniserServeur) {
    try {
      await fetch("/api/langue", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Guilde": "1" },
        credentials: "same-origin",
        body: JSON.stringify({ langue: code }),
      });
    } catch { /* pas encore appairé ou hors ligne : localStorage suffit */ }
  }
  if (recharger && typeof location !== "undefined") location.reload();
  return code;
}

// Les autres modules attendent la fin de celui-ci : leurs textes sont traduits dès leur chargement.
if (typeof document !== "undefined" && document.documentElement) await initI18n();

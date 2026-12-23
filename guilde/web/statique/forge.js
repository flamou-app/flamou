// La forge du Forgeron, à gauche du feu de camp : un foyer de granit sous sa hotte, un soufflet, une goulotte, l'enclume sur
// sa souche et le râtelier d'outils. C'est le seul agent qui a son atelier dehors : c'est lui qui crée les autres.
// - Au repos, les braises respirent et le marteau repose par terre. Endormi (ou en pause), la forge est froide.
// - Au début d'une création, le Forgeron se penche pour ramasser son marteau, forge, puis le repose souplement au sol.
// - Elle ne travaille que pendant une vraie création d'agent ou de groupe par le Forgeron (ses outils forge_brouillon,
//   forge_espace, forge_tester, forge_installer sur un agent qui n'existe pas encore) : le four s'embrase, le métal coule
//   par la goulotte jusqu'à l'enclume, il frappe, et le lingot prend peu à peu la forme et la couleur du nouvel agent
//   (une forme par agent pour un groupe). Quand l'agent est vraiment installé, il ouvre les yeux, descend de l'enclume à côté du Forgeron et marche jusqu'au feu.
// - Tout bouge en CSS, seulement transform et opacity ; rien quand l'onglet est caché (body.cachee) ; mode calme : image fixe.
// Pendant une vraie création, le Forgeron fait glisser ses lunettes de forge du front sur ses yeux, et les relève à la fin.
// campement.js la pose et lui passe les événements ; le Forgeron reste un .autour comme les autres (l'établi peut l'emmener).
import { apparence, DESSINS } from "/s/avatars.js";

const P = { bois: "#6E4630", boisClair: "#8F5E40", boisBout: "#C08A5C", boisSombre: "#5E3722", granit: "#3D3F54", granitHaut: "#5B5D75",
  granitLum: "#C98A6B", granitSombre: "#2A2C3D", fer: "#2B2F42", ferMoyen: "#4A4F66", ferClair: "#8C93AD", ferEclat: "#C9CEE0",
  braise: "#FF6A3D", orange: "#FF8A3D", ambre: "#FFB03A", jaune: "#FFD978", blanc: "#FFF1B8", cuir: "#8A5238", cuirClair: "#A8673F" };
const VB = [-40, -50, 350, 245];                       // le dessin : 350 × 245, sol à y = 186
const SOUFFLET = -60, SOL_FORGERON = 189;              // le bout du soufflet, et le sol sous les pieds du Forgeron (dans le dessin)
const X = (x) => ((x - VB[0]) / VB[2] * 100).toFixed(2) + "%", Y = (y) => ((y - VB[1]) / VB[3] * 100).toFixed(2) + "%";
const MAIN = [222, 104], FRAPPE = [182, 108];          // le marteau tourne autour de la main ; il frappe là, sur l'enclume
const n1 = (x) => +x.toFixed(1);

// --- les pièces du décor --------------------------------------------------------------------------------
const granit = (x, y, w, h) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${Math.min(5, h / 3)}" fill="${P.granit}"/><rect x="${x + 1.5}" y="${y + 1.2}" width="${w - 3}" height="${h * 0.48}" rx="${Math.min(4, h / 4)}" fill="${P.granitHaut}"/>`;
const rangee = (x0, y, h, largeurs) => { let x = x0, s = ""; for (const w of largeurs) { s += granit(x, y, w - 1.6, h); x += w; } return s; };
const cernes = (x, y, rx, ry) => `<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="#8A5238"/><ellipse cx="${x}" cy="${y}" rx="${rx * 0.86}" ry="${ry * 0.82}" fill="#E6B884"/>
  <g fill="none" stroke="#B57C4E" stroke-width="1.1"><ellipse cx="${x}" cy="${y}" rx="${rx * 0.57}" ry="${ry * 0.55}"/><ellipse cx="${x}" cy="${y}" rx="${rx * 0.27}" ry="${ry * 0.26}"/></g>`;
const marteauCourt = (x, y, angle, s = 1) => `<g transform="translate(${x} ${y}) rotate(${angle}) scale(${s})"><rect x="-2.6" y="-34" width="5.2" height="36" rx="2.4" fill="${P.boisClair}"/><path d="M-1.2 -30V-2" stroke="${P.boisBout}" stroke-width="1.3" stroke-linecap="round"/>
  <rect x="-11" y="-42" width="22" height="10" rx="2.5" fill="${P.ferMoyen}"/><rect x="-11" y="-42" width="22" height="3.6" rx="1.8" fill="${P.ferClair}"/><rect x="8" y="-43" width="5" height="12" rx="1.6" fill="${P.fer}"/></g>`;
const epee = (x, y, h, garde = "#B87349") => `<g transform="translate(${x} ${y})"><path d="M-3 ${-h * 0.22}V${-h + 7}L0 ${-h}L3 ${-h + 7}V${-h * 0.22}Z" fill="${P.ferClair}"/><path d="M0 ${-h * 0.23}V${-h + 4}" stroke="${P.ferEclat}" stroke-width="1"/>
  <rect x="-9" y="${-h * 0.24}" width="18" height="3.6" rx="1.8" fill="${garde}"/><rect x="-2" y="${-h * 0.21}" width="4" height="${h * 0.17}" rx="1.4" fill="${P.bois}"/><circle cx="0" cy="-2.6" r="3" fill="${garde}"/></g>`;
const hache = (x, y, h, a) => `<g transform="translate(${x} ${y}) rotate(${a})"><rect x="-2" y="${-h}" width="4" height="${h}" rx="2" fill="${P.boisClair}"/><path d="M2 ${-h + 3}Q14 ${-h - 2} 16 ${-h + 10}Q10 ${-h + 9} 2 ${-h + 15}Z" fill="${P.ferMoyen}"/>
  <path d="M12 ${-h}Q15 ${-h + 4} 16 ${-h + 9}" stroke="${P.ferEclat}" stroke-width="1.3" fill="none" stroke-linecap="round"/></g>`;
const rondache = (cx, cy, r) => `<circle cx="${cx}" cy="${cy + 1.5}" r="${r}" fill="#000" opacity=".3"/><circle cx="${cx}" cy="${cy}" r="${r}" fill="${P.ferMoyen}"/><circle cx="${cx}" cy="${cy}" r="${r * 0.86}" fill="${P.boisClair}"/>
  <path d="M${cx - r * 0.3} ${cy - r * 0.8}V${cy + r * 0.8}M${cx + r * 0.3} ${cy - r * 0.8}V${cy + r * 0.8}" stroke="${P.bois}" stroke-width="1.2"/><circle cx="${cx}" cy="${cy}" r="${r * 0.26}" fill="${P.ferClair}"/><circle cx="${cx - r * 0.07}" cy="${cy - r * 0.08}" r="${r * 0.1}" fill="${P.ferEclat}"/>`;
const tonneau = (x, y, s) => `<g transform="translate(${x} ${y}) scale(${s})"><ellipse cx="0" cy="30" rx="16" ry="3.5" fill="#000" opacity=".35"/><path d="M-13 0Q-16 15 -13 30H13Q16 15 13 0Z" fill="#8A5238"/>
  <path d="M-5 1Q-6 15 -5 30M5 1Q6 15 5 30" stroke="${P.bois}" stroke-width="1.2"/><path d="M-14.6 7H14.6M-14.6 23H14.6" stroke="${P.ferMoyen}" stroke-width="2.6"/><path d="M-11 4Q-13 15 -11 27" stroke="${P.boisBout}" stroke-width="1.6" fill="none" stroke-linecap="round" opacity=".7"/>
  <ellipse cx="0" cy="0" rx="13" ry="3.6" fill="${P.bois}"/><ellipse cx="0" cy="0.4" rx="11" ry="2.7" fill="#1C2038"/></g>`;
// L'enclume sur sa souche (x, y : le dessus de la souche).
const enclume = (x, y) => `<g transform="translate(${x} ${y})"><ellipse cx="0" cy="36" rx="30" ry="5" fill="#000" opacity=".35"/><path d="M-21 6V32Q-21 38 -12 38H12Q21 38 21 32V6Z" fill="${P.bois}"/>
  <path d="M-14 12V33M-4 10V35M8 13V31" stroke="${P.boisSombre}" stroke-width="2" stroke-linecap="round"/><path d="M-19 14V28" stroke="${P.boisClair}" stroke-width="2.2" stroke-linecap="round"/>${cernes(0, 6, 21, 6.4)}
  <path d="M-14 6L-10 -2H10L14 6Z" fill="${P.fer}"/><path d="M-8 -2L-6 -10H6L8 -2Z" fill="${P.fer}"/>
  <path d="M-26 -20H24Q28 -20 28 -16V-12Q28 -9 24 -9L10 -10H-8L-16 -12Q-30 -12 -40 -17Q-30 -19 -26 -20Z" fill="${P.ferMoyen}"/>
  <path d="M-26 -20H24Q28 -20 28 -17H-33Q-30 -19 -26 -20Z" fill="${P.ferClair}"/><path d="M-24 -20.6H22" stroke="${P.ferEclat}" stroke-width="1.1" stroke-linecap="round"/>
  <path d="M-39 -17Q-30 -12 -16 -12" stroke="${P.orange}" stroke-width="1.4" fill="none" opacity=".7"/></g>`;
// Le marteau du Forgeron, manche vers la droite depuis la main ; la tête au bout. Le calque entier tourne autour de la main.
const MARTEAU = `<g transform="translate(${MAIN[0]} ${MAIN[1]})"><rect x="0" y="-3" width="40" height="6" rx="3" fill="${P.boisClair}"/><path d="M5 -1.4H34" stroke="${P.boisBout}" stroke-width="1.4" stroke-linecap="round"/>
  <rect x="-2" y="-3.6" width="12" height="7.2" rx="2.4" fill="${P.cuir}"/><rect x="33" y="-11" width="14" height="22" rx="3" fill="${P.ferMoyen}"/><rect x="33" y="-11" width="5" height="22" rx="2.4" fill="${P.ferClair}"/>
  <rect x="45" y="-12.5" width="4" height="25" rx="1.6" fill="${P.fer}"/></g>`;
const OMBRE_MARTEAU = `<ellipse cx="216" cy="193.8" rx="27" ry="3.2" fill="#000" opacity=".36"/>`;
// Des étincelles en gerbe autour de (cx, cy), vers le haut.
function gerbe(cx, cy, r, nb, graine) {
  let s = "";
  for (let i = 0; i < nb; i++) {
    const h = (k) => { const v = Math.sin(i * k + graine) * 43758.5; return v - Math.floor(v); };
    const a = -Math.PI * (0.06 + 0.88 * h(12.9898)), d = r * (0.4 + 0.7 * h(78.233)), l = 2.2 + (i % 3) * 1.2;
    const x = cx + Math.cos(a) * d, y = cy + Math.sin(a) * d;
    s += `<path d="M${n1(x)} ${n1(y)}l${n1(Math.cos(a) * l)} ${n1(Math.sin(a) * l)}" stroke="${i % 3 ? P.jaune : P.blanc}" stroke-width="${i % 2 ? 1.4 : 1.9}" stroke-linecap="round"/>`;
  }
  return s;
}

// Le décor froid (la forge éteinte) ; la chaleur se pose par-dessus, en calques dont seule l'opacité change.
const FOND = `<ellipse cx="150" cy="191" rx="150" ry="7" fill="#000" opacity=".3"/>
  <g><path d="M226 186V70M292 186V70" stroke="${P.bois}" stroke-width="6" stroke-linecap="round"/><path d="M224.5 182V74M290.5 182V74" stroke="${P.boisClair}" stroke-width="1.6" stroke-linecap="round"/>
  <rect x="216" y="72" width="86" height="7" rx="3.5" fill="${P.boisClair}"/><path d="M220 73.6h78" stroke="${P.boisBout}" stroke-width="1.3" stroke-linecap="round"/><rect x="220" y="140" width="78" height="5" rx="2.5" fill="${P.bois}"/>
  <g stroke="${P.ferMoyen}" stroke-width="2.4" stroke-linecap="round" fill="none"><path d="M238 79L244 128M246 79L238 128"/><path d="M237 128q-2 4 1 7M245 128q2 4 -1 7"/></g><circle cx="241.6" cy="98" r="2" fill="${P.ferClair}"/>
  ${marteauCourt(258, 80, 180, 0.62)}<rect x="273" y="80" width="5" height="40" rx="2" fill="${P.ferMoyen}"/><rect x="272.6" y="76" width="6" height="7" rx="2" fill="${P.bois}"/>
  ${marteauCourt(286, 80, 180, 0.5)}${epee(248, 184, 92)}${epee(266, 184, 80, "#C98A58")}${hache(281, 184, 66, -6)}${rondache(286, 166, 19)}</g>
  <g class="f-soufflet" transform="translate(14 131) scale(1.25) translate(-14 -131)">
    <g class="f-soufflet-cuir"><path d="M-31 119L8 128V134L-31 145Z" fill="${P.cuirClair}"/><path d="M-23 121L-27 132L-23 143M-14 123L-18 132L-14 141M-5 125.4L-9 131.6L-5 138.6" stroke="${P.cuir}" stroke-width="1.7" fill="none" stroke-linejoin="round"/></g>
    <g class="f-soufflet-haut"><path d="M-34 117L-44 111" stroke="${P.boisClair}" stroke-width="3.6" stroke-linecap="round"/><path d="M-35 114.6Q-14 118 9 125.4L8 129Q-14 122.6 -35 119Z" fill="${P.boisClair}"/></g>
    <g class="f-soufflet-bas"><path d="M-34 146L-44 152" stroke="${P.boisClair}" stroke-width="3.6" stroke-linecap="round"/><path d="M-35 149Q-14 146 9 136.6L8 133Q-14 142 -35 145Z" fill="${P.bois}"/></g>
    <path d="M8 128.6L17 129.6V132.6L8 133.6Z" fill="${P.ferMoyen}"/></g>
  <path d="M28 74L42 38H96L110 74Z" fill="${P.granit}"/><path d="M42 38H96L98 44H40Z" fill="${P.granitHaut}"/><path d="M34 58H104M38 48H100" stroke="${P.granitSombre}" stroke-width="1.2"/>
  <rect x="50" y="2" width="38" height="36" fill="${P.granit}"/>${rangee(50, 2, 9, [20, 18])}${rangee(50, 11, 9, [12, 26])}${rangee(50, 20, 9, [22, 16])}${rangee(50, 29, 9, [14, 24])}<rect x="46" y="-2" width="46" height="6" rx="3" fill="${P.granitHaut}"/>
  <rect x="18" y="72" width="102" height="44" rx="4" fill="#1E1724"/><path d="M18 76H120V85Q108 79 69 79Q30 79 18 85Z" fill="#140F1A" opacity=".75"/>
  <path d="M22 115Q26 105 40 105Q54 103 69 104Q84 103 98 105Q112 105 116 115Z" fill="#2D222B"/>
  <path d="M28 111q5 -2.5 11 0M47 109q6 -2.5 12 0M67 110q6 -3 12 0M88 109q5 -2.5 11 0" stroke="#422B30" stroke-width="2" stroke-linecap="round" fill="none"/>
  <rect x="12" y="114" width="114" height="10" rx="4" fill="${P.granitHaut}"/>${rangee(14, 124, 15, [30, 26, 34, 22])}${rangee(14, 139, 15, [20, 34, 24, 34])}${rangee(14, 154, 15, [28, 22, 30, 32])}${rangee(14, 169, 17, [34, 30, 24, 24])}
  <path d="M10 72L128 72L124 78H14Z" fill="${P.granitHaut}"/>
  <path d="M113 99L166 111" stroke="${P.fer}" stroke-width="7" stroke-linecap="round"/><path d="M113.4 97.2L165.6 109.2" stroke="${P.ferMoyen}" stroke-width="2.4" stroke-linecap="round"/>`;
// La chaleur : lit de braises rouges/sombres au fond du foyer, lumière sur le granit et le sol.
const CHAUD = `<defs><radialGradient id="fg-braises" cx=".5" cy=".85" r=".72"><stop offset="0" stop-color="${P.ambre}"/><stop offset=".38" stop-color="#E85320"/><stop offset=".75" stop-color="#8C2314"/><stop offset="1" stop-color="#4A1412"/></radialGradient>
  <radialGradient id="fg-gueule" cx=".5" cy=".95" r=".85"><stop offset="0" stop-color="#7A2B16" stop-opacity=".85"/><stop offset=".55" stop-color="#3E1818" stop-opacity=".4"/><stop offset="1" stop-color="${P.granitSombre}" stop-opacity="0"/></radialGradient>
  <radialGradient id="fg-halo"><stop offset="0" stop-color="${P.ambre}" stop-opacity=".38"/><stop offset="1" stop-color="${P.orange}" stop-opacity="0"/></radialGradient></defs>
  <rect x="18" y="72" width="102" height="44" rx="4" fill="url(#fg-gueule)"/>
  <path d="M22 115Q26 105 40 105Q54 103 69 104Q84 103 98 105Q112 105 116 115Z" fill="url(#fg-braises)"/>
  <ellipse cx="36" cy="112" rx="6" ry="2.5" fill="#4A1713"/><ellipse cx="55" cy="113" rx="7" ry="2.7" fill="#591A14"/><ellipse cx="78" cy="112.5" rx="6.5" ry="2.5" fill="#4A1713"/><ellipse cx="98" cy="112" rx="5.5" ry="2.4" fill="#591A14"/>
  <path d="M28 111q5 -2 10 0M44 109q6 -2.5 12 0M63 110q6 -2.5 12 0M84 109q6 -2 11 0M51 113q5 -1.5 9 0M73 113q5 -1.5 9 0" stroke="#FF9B3D" stroke-width="1.6" stroke-linecap="round" fill="none" opacity=".88"/>
  <path d="M16 115.6H122" stroke="${P.granitLum}" stroke-width="1.5" stroke-linecap="round"/><path d="M17 125.6h26M47 125.6h22M73 125.6h30M107 125.6h16" stroke="${P.granitLum}" stroke-width="1.3" stroke-linecap="round" opacity=".5"/>
  <path d="M28 74L110 74" stroke="${P.orange}" stroke-width="1.6" opacity=".8"/><path d="M113.4 97.2L165.6 109.2" stroke="${P.orange}" stroke-width="1" opacity=".55"/>
  <path d="M190 134.6Q178 136 166 135" stroke="${P.orange}" stroke-width="1.2" opacity=".5"/><ellipse cx="69" cy="96" rx="70" ry="44" fill="url(#fg-halo)"/>`;
// La lumière du foyer sur le sol, sous le décor.
const SOL = `<ellipse cx="150" cy="188" rx="160" ry="20" fill="${P.orange}" opacity=".16"/><ellipse cx="96" cy="186" rx="80" ry="10" fill="${P.ambre}" opacity=".3"/>`;
// Les flammes du foyer : langues superposées (rouge-orangé, orange vif, cœur jaune/blanc) découpées dans la voûte,
// qui dansent indépendamment et flambent plus haut et plus clair à chaque poussée du soufflet.
const FLAMMES = `<defs><clipPath id="fg-foyer-clip"><rect x="18" y="77" width="102" height="38" rx="3"/></clipPath>
  <radialGradient id="fg-eclat" cx=".5" cy=".9" r=".82"><stop offset="0" stop-color="${P.blanc}" stop-opacity=".95"/><stop offset=".45" stop-color="${P.jaune}" stop-opacity=".6"/><stop offset="1" stop-color="${P.orange}" stop-opacity="0"/></radialGradient></defs>
  <g clip-path="url(#fg-foyer-clip)">
    <rect class="f-eclat-souffle f-eclat-fond" x="18" y="77" width="102" height="38" fill="url(#fg-eclat)"/>
    <g class="f-souffle-flammes">
      <path class="f-langue l1" d="M24 114C22 106 27 101 31 94C32 99 39 103 40 114Z" fill="#DF421E"/>
      <path class="f-langue l2" d="M36 114C34 103 41 97 44 88C49 95 54 101 53 114Z" fill="${P.braise}"/>
      <path class="f-langue l3" d="M48 114C46 101 54 95 60 84C63 92 71 98 69 114Z" fill="${P.braise}"/>
      <path class="f-langue l4" d="M64 114C62 102 69 96 74 86C79 93 85 100 83 114Z" fill="#F25626"/>
      <path class="f-langue l5" d="M79 114C78 104 84 98 89 90C93 96 98 102 97 114Z" fill="${P.braise}"/>
      <path class="f-langue l6" d="M93 114C93 107 98 102 102 95C107 101 112 106 110 114Z" fill="#DF421E"/>
      <path class="f-langue m1" d="M31 114C30 107 35 102 39 95C43 101 47 106 46 114Z" fill="${P.orange}"/>
      <path class="f-langue m2" d="M45 114C44 104 50 98 54 90C58 97 63 103 62 114Z" fill="${P.ambre}"/>
      <path class="f-langue m3" d="M58 114C57 103 63 97 69 89C74 96 79 102 78 114Z" fill="${P.ambre}"/>
      <path class="f-langue m4" d="M74 114C73 105 78 100 83 92C87 98 92 104 91 114Z" fill="${P.orange}"/>
      <path class="f-langue m5" d="M88 114C88 108 92 104 96 97C100 103 104 108 103 114Z" fill="${P.orange}"/>
      <path class="f-langue c1" d="M42 114C42 108 45 104 49 99C53 104 56 108 55 114Z" fill="${P.jaune}"/>
      <path class="f-langue c2" d="M55 114C54 106 59 101 63 95C67 101 71 106 70 114Z" fill="${P.jaune}"/>
      <path class="f-langue c3" d="M69 114C68 107 72 102 76 96C80 102 84 107 83 114Z" fill="${P.jaune}"/>
      <path class="f-langue c4" d="M82 114C82 109 85 105 88 100C92 105 95 109 94 114Z" fill="${P.jaune}"/>
      <path class="f-eclat-souffle f-eclat-coeur" d="M46 114C46 107 51 102 55 95C59 101 64 96 69 90C74 96 78 101 82 95C86 102 90 107 91 114Z" fill="${P.blanc}"/>
    </g>
    <g class="f-lit-braises"><ellipse cx="32" cy="114.2" rx="8" ry="2.6" fill="#5A1A14"/><ellipse cx="50" cy="114.6" rx="9" ry="2.5" fill="#4A1511"/><ellipse cx="69" cy="114.4" rx="10" ry="2.6" fill="#5E1C14"/><ellipse cx="88" cy="114.6" rx="9" ry="2.4" fill="#4A1511"/><ellipse cx="104" cy="114.2" rx="7" ry="2.4" fill="#5A1A14"/><path d="M27 113.2q5 -1.8 10 0M45 113.5q6 -2 12 0M64 113.2q6 -2 12 0M83 113.6q6 -1.8 11 0M99 113.4q4 -1.4 8 0" stroke="#FF8A38" stroke-width="1.5" stroke-linecap="round" fill="none" opacity=".9"/></g>
  </g>`;
const BRAISE = `<circle cx="72" cy="92" r="1.3" fill="${P.jaune}"/>`;          // l'étincelle qui s'échappe parfois, au repos
const FUMEE = `<g fill="#AEB4CC"><circle cx="70" cy="-8" r="6" opacity=".09"/><circle cx="76" cy="-16" r="7.5" opacity=".06"/></g>`;

// Une pièce sur l'enclume : le lingot brut, la forme encore rouge, la forme à la couleur de l'agent (et ses yeux, à la fin).
function piece(id, i, n) {
  const { forme, couleur } = apparence({ id }), larg = n > 1 ? 20 : 28, cx = n > 1 ? 172 + i * (40 / Math.max(1, n - 1)) : FRAPPE[0];
  const d = DESSINS[forme];
  return `<span class="f-piece" data-agent="${String(id).replace(/"/g, "&quot;")}" style="left:${X(cx - larg / 2)};top:${Y(134 - larg)};width:${(larg / VB[2] * 100).toFixed(2)}%;height:${(larg / VB[3] * 100).toFixed(2)}%;--delai:${(1.25 + i * 0.2).toFixed(2)}s">
    <svg class="brut" viewBox="0 0 100 100"><rect x="10" y="62" width="80" height="34" rx="12" fill="${P.braise}"/><rect x="16" y="64" width="68" height="20" rx="9" fill="${P.jaune}"/><rect x="26" y="66" width="40" height="6" rx="3" fill="${P.blanc}"/></svg>
    <svg class="chaud" viewBox="0 0 100 100"><g fill="${P.orange}" stroke="${P.braise}" stroke-width="6" stroke-linejoin="round">${d}</g><g fill="${P.jaune}" transform="translate(20 22) scale(.6)">${d}</g></svg>
    <svg class="froid" viewBox="0 0 100 100"><g fill="${couleur}" stroke="${couleur}" stroke-width="2" stroke-linejoin="round">${d}</g><path d="M30 30Q42 20 56 22" stroke="#fff" stroke-width="5" stroke-linecap="round" fill="none" opacity=".35"/></svg>
    <svg class="yeux" viewBox="0 0 100 100"><ellipse cx="40" cy="54" rx="6" ry="9" fill="#111"/><ellipse cx="60" cy="54" rx="6" ry="9" fill="#111"/><circle cx="42" cy="50" r="2" fill="#fff"/><circle cx="62" cy="50" r="2" fill="#fff"/></svg></span>`;
}

// --- le mouvement : seulement transform et opacity, en CSS -------------------------------------------
const STYLE = `
#forge { position: absolute; pointer-events: none; }
#forge .autour { pointer-events: auto; } #forge .autour:hover, #forge .autour:focus-visible { z-index: 5 !important; }
.f-couche { position: absolute; left: 0; top: 0; width: 100%; height: 100%; overflow: visible; }
.f-lueur { position: absolute; border-radius: 50%; background: radial-gradient(closest-side, rgba(255,150,61,.32), rgba(255,122,61,.1) 55%, rgba(255,122,61,0)); transition: opacity 1.2s; }
.f-dort .f-lueur { opacity: .12; } .f-attente .f-lueur { opacity: .5; } .f-repos .f-lueur { opacity: .75; }
.f-chaud, .f-flammes, .f-braise, .f-fumee, .f-coulee, .f-goutte, .f-etincelles, .f-piece > * { opacity: 0; }
.f-chaud { transition: opacity 1.2s; }
.f-devant { z-index: 6; } .f-pieces { position: absolute; inset: 0; z-index: 7; } .f-ombre-marteau { z-index: 7; } .f-marteau { z-index: 8; } .f-etincelles { z-index: 9; }
.f-marteau { transform-origin: ${X(MAIN[0])} ${Y(MAIN[1])}; transform: translate(5.71%, 35.10%) rotate(193deg); transition: transform .8s cubic-bezier(.4,0,.2,1); }
.f-etincelles { transform-origin: ${X(FRAPPE[0])} ${Y(FRAPPE[1])}; }
.f-flammes { transform-origin: ${X(69)} ${Y(114)}; transition: opacity .8s; }
.f-langue { transform-box: fill-box; transform-origin: 50% 100%; }
.f-souffle-flammes { transform-box: view-box; transform-origin: 69px 114px; }
.f-eclat-souffle { transform-box: view-box; transform-origin: 69px 114px; opacity: .16; }
.f-soufflet-cuir { transform-box: view-box; transform-origin: 8px 131px; }
.f-soufflet-haut { transform-box: view-box; transform-origin: 8px 128px; }
.f-soufflet-bas { transform-box: view-box; transform-origin: 8px 134px; }
.f-coulee { position: absolute; left: ${X(113.5)}; top: ${Y(97.4)}; width: ${(54.2 / VB[2] * 100).toFixed(2)}%; height: ${(3.2 / VB[3] * 100).toFixed(2)}%; transform-origin: 0 50%; transform: rotate(12.8deg); overflow: hidden; border-radius: 9px; }
.f-coulee i { position: absolute; inset: 0; border-radius: inherit; }
.f-metal { background: linear-gradient(90deg, ${P.braise}, ${P.jaune} 55%, ${P.blanc}); transform: translateX(-101%); }
.f-reflet { background: linear-gradient(90deg, transparent, rgba(255,255,255,.75), transparent); width: 30%; transform: translateX(-120%); }
.f-goutte { position: absolute; left: ${X(166)}; top: ${Y(110)}; width: .9%; height: 2.6%; border-radius: 40% 40% 50% 50%; background: ${P.jaune}; }
.f-piece { position: absolute; transform-origin: 50% 100%; } .f-piece > svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
.f-piece > * { transform-origin: 50% 100%; transition: opacity 2.4s, transform .85s ease-out; }
#forge .forge-perso .avatar { transform-origin: 50% 100%; }

/* au repos : flammes vivantes qui dansent, soufflet qui ravive le foyer par poussées, étincelle et fumée */
.f-repos .f-chaud { animation: f-chaud-souffle 6s ease-in-out infinite; }
.f-repos .f-lueur { animation: f-lueur-souffle 6s ease-in-out infinite; }
.f-repos .f-flammes { opacity: .96; }
.f-repos .f-soufflet-cuir { animation: f-soufflet-cuir-repos 6s ease-in-out infinite; }
.f-repos .f-soufflet-haut { animation: f-soufflet-haut-repos 6s ease-in-out infinite; }
.f-repos .f-soufflet-bas { animation: f-soufflet-bas-repos 6s ease-in-out infinite; }
.f-repos .f-souffle-flammes { animation: f-flammes-souffle-repos 6s ease-in-out infinite; }
.f-repos .f-eclat-souffle { animation: f-eclat-souffle-repos 6s ease-in-out infinite; }
.f-repos .f-braise { animation: f-braise 7s ease-out 2s infinite; }
.f-repos .f-fumee, .f-travail .f-fumee, .f-attente .f-fumee { animation: f-fumee 5s ease-out infinite; }
/* danse individuelle de chaque langue de flamme (déphasées, seulement transform et opacity) */
.f-repos .f-langue.l1, .f-travail .f-langue.l1, .f-fini .f-langue.l1, .f-attente .f-langue.l1 { animation: f-langue-a 1.18s ease-in-out -.2s infinite alternate; }
.f-repos .f-langue.l2, .f-travail .f-langue.l2, .f-fini .f-langue.l2, .f-attente .f-langue.l2 { animation: f-langue-b .96s ease-in-out -.55s infinite alternate; }
.f-repos .f-langue.l3, .f-travail .f-langue.l3, .f-fini .f-langue.l3, .f-attente .f-langue.l3 { animation: f-langue-c 1.28s ease-in-out -.8s infinite alternate; }
.f-repos .f-langue.l4, .f-travail .f-langue.l4, .f-fini .f-langue.l4, .f-attente .f-langue.l4 { animation: f-langue-b 1.06s ease-in-out -.3s infinite alternate; }
.f-repos .f-langue.l5, .f-travail .f-langue.l5, .f-fini .f-langue.l5, .f-attente .f-langue.l5 { animation: f-langue-a 1.24s ease-in-out -.95s infinite alternate; }
.f-repos .f-langue.m1, .f-travail .f-langue.m1, .f-fini .f-langue.m1, .f-attente .f-langue.m1 { animation: f-langue-b .88s ease-in-out -.15s infinite alternate; }
.f-repos .f-langue.m2, .f-travail .f-langue.m2, .f-fini .f-langue.m2, .f-attente .f-langue.m2 { animation: f-langue-c .94s ease-in-out -.62s infinite alternate; }
.f-repos .f-langue.m3, .f-travail .f-langue.m3, .f-fini .f-langue.m3, .f-attente .f-langue.m3 { animation: f-langue-a .84s ease-in-out -.4s infinite alternate; }
.f-repos .f-langue.m4, .f-travail .f-langue.m4, .f-fini .f-langue.m4, .f-attente .f-langue.m4 { animation: f-langue-b .92s ease-in-out -.75s infinite alternate; }
.f-repos .f-langue.c1, .f-travail .f-langue.c1, .f-fini .f-langue.c1, .f-attente .f-langue.c1 { animation: f-langue-c .76s ease-in-out -.25s infinite alternate; }
.f-repos .f-langue.c2, .f-travail .f-langue.c2, .f-fini .f-langue.c2, .f-attente .f-langue.c2 { animation: f-langue-a .72s ease-in-out -.5s infinite alternate; }
.f-repos .f-langue.l6, .f-travail .f-langue.l6, .f-fini .f-langue.l6, .f-attente .f-langue.l6 { animation: f-langue-c 1.12s ease-in-out -.65s infinite alternate; }
.f-repos .f-langue.m5, .f-travail .f-langue.m5, .f-fini .f-langue.m5, .f-attente .f-langue.m5 { animation: f-langue-a .9s ease-in-out -.35s infinite alternate; }
.f-repos .f-langue.c3, .f-travail .f-langue.c3, .f-fini .f-langue.c3, .f-attente .f-langue.c3 { animation: f-langue-b .8s ease-in-out -.1s infinite alternate; }
.f-repos .f-langue.c4, .f-travail .f-langue.c4, .f-fini .f-langue.c4, .f-attente .f-langue.c4 { animation: f-langue-c .78s ease-in-out -.48s infinite alternate; }
/* en attente (la création attend l'utilisateur) : la forge couve, flammes basses, la pièce refroidit sur l'enclume */
.f-attente .f-chaud { opacity: .48; }
.f-attente .f-flammes { opacity: .68; }
.f-attente .f-souffle-flammes { transform: scale(.92, .72); }
.f-attente .f-eclat-souffle { opacity: .06; }
/* endormi : forge froide, marteau posé par terre */
/* au travail : le soufflet pompe en rythme, le four s'embrase, le métal coule, il frappe, la pièce prend forme */
.f-travail .f-chaud, .f-fini .f-chaud { opacity: 1; }
.f-travail .f-lueur { animation: f-lueur-souffle-travail 2.5s ease-in-out infinite; }
.f-travail .f-flammes, .f-fini .f-flammes { opacity: 1; }
.f-travail .f-soufflet-cuir { animation: f-soufflet-cuir-travail 2.5s ease-in-out infinite; }
.f-travail .f-soufflet-haut { animation: f-soufflet-haut-travail 2.5s ease-in-out infinite; }
.f-travail .f-soufflet-bas { animation: f-soufflet-bas-travail 2.5s ease-in-out infinite; }
.f-travail .f-souffle-flammes { animation: f-flammes-souffle-travail 2.5s ease-in-out infinite; }
.f-travail .f-eclat-souffle { animation: f-eclat-souffle-travail 2.5s ease-in-out infinite; }
.f-fini .f-souffle-flammes { transform: scale(1.04, 1.15); }
.f-fini .f-eclat-souffle { opacity: .45; }
.f-travail .f-coulee { opacity: 1; }
.f-travail .f-metal { animation: f-coule 1.4s ease-in .2s forwards; }
.f-travail .f-reflet { animation: f-reflet 1s linear 1.6s infinite; }
.f-travail.f-e1 .f-goutte { animation: f-goutte .55s ease-in 1.3s infinite; }
.f-travail .f-piece { animation: f-nait .6s cubic-bezier(.3,1.5,.5,1) 1.2s both, f-ecrase 1.25s ease-out 2s infinite; }
.f-travail .f-marteau { transition: none; animation: f-ramasse 1.35s cubic-bezier(.4,0,.2,1) .35s both, f-frappe 1.25s ease-in 2s infinite; }
.f-travail .f-ombre-marteau { animation: f-ombre-leve .45s ease-out .55s forwards; }
.f-travail .f-etincelles.a { animation: f-gerbe 2.5s linear 2s infinite; } .f-travail .f-etincelles.b { animation: f-gerbe 2.5s linear 3.25s infinite; }
.f-travail .forge-perso .avatar { animation: f-penche 1.35s cubic-bezier(.4,0,.2,1) .25s both, f-elan 1.25s ease-in-out 2s infinite; }
/* retour au repos : le Forgeron repose souplement le marteau par terre */
.f-repose .f-marteau { transition: none; animation: f-repose-marteau .95s cubic-bezier(.4,0,.2,1) both; }
.f-repose .forge-perso .avatar { animation: f-repose-perso .95s cubic-bezier(.4,0,.2,1) both; }
.f-repose .f-ombre-marteau { animation: f-ombre-pose .55s ease-in .35s both; }
/* la pièce, étape par étape (vraies étapes du Forgeron : brouillon, essais au banc, carte d'installation) :
   fer liquide orange brûlant qui grandit petit à petit sous les coups puis refroidit vers sa vraie couleur */
.f-e1 .f-piece > svg { transform: scale(.74); } .f-e2 .f-piece > svg { transform: scale(.9); } .f-e3 .f-piece > svg { transform: scale(1.06); } .f-fini .f-piece > svg { transform: scale(1.16); }
.f-e1 .f-piece .brut { opacity: 1; } .f-e1.f-travail .f-piece .brut { animation: f-sefface 3.2s ease-in-out 3.2s forwards; } .f-e1.f-travail .f-piece .chaud { animation: f-apparait 3.2s ease-in-out 3.2s forwards; }
.f-e2 .f-piece .chaud, .f-e3 .f-piece .chaud { opacity: 1; } .f-e2 .f-piece .froid { opacity: .35; } .f-e3 .f-piece .froid { opacity: .72; }
.f-attente .f-piece .chaud { opacity: .3; } .f-attente.f-e1 .f-piece .brut { opacity: .6; } .f-attente .f-piece .froid { opacity: .85; }
/* l'agent est vraiment installé : il finit de refroidir vers sa vraie couleur, ouvre les yeux puis descend au sol devant l'enclume */
.f-fini .f-piece .froid { opacity: 1; transition-duration: .7s; } .f-fini .f-piece .yeux { opacity: 1; transition: opacity .35s .65s; }
.f-fini .f-piece { animation: f-descente .85s cubic-bezier(.35,0,.55,1) var(--delai, 1.25s) forwards; } .f-fini .f-etincelles.a { animation: f-gerbe-une 1s ease-out .3s both; }
@keyframes f-chaud-souffle { 0%, 54%, 92%, 100% { opacity: .76; } 64%, 76% { opacity: 1; } }
@keyframes f-lueur-souffle { 0%, 54%, 92%, 100% { opacity: .68; } 64%, 76% { opacity: 1; } }
@keyframes f-lueur-souffle-travail { 0%, 38%, 88%, 100% { opacity: .82; } 54%, 68% { opacity: 1; } }
@keyframes f-langue-a { 0% { transform: scale(.96, .88) skewX(-3deg); opacity: .88; } 50% { transform: scale(1.04, 1.07) skewX(2.5deg); opacity: 1; } 100% { transform: scale(.98, .95) skewX(-1.5deg); opacity: .92; } }
@keyframes f-langue-b { 0% { transform: scale(1.03, .92) skewX(3deg); opacity: .9; } 50% { transform: scale(.95, 1.09) skewX(-2.5deg); opacity: 1; } 100% { transform: scale(1.02, .96) skewX(1.5deg); opacity: .93; } }
@keyframes f-langue-c { 0% { transform: scale(.97, .9) rotate(-1.6deg); opacity: .9; } 50% { transform: scale(1.05, 1.1) rotate(1.8deg); opacity: 1; } 100% { transform: scale(.99, .94) rotate(-.8deg); opacity: .94; } }
@keyframes f-soufflet-cuir-repos { 0%, 52%, 88%, 100% { transform: scale(1, 1); } 58% { transform: scale(1, 1.08); } 67%, 72% { transform: scale(1, .52); } }
@keyframes f-soufflet-haut-repos { 0%, 52%, 88%, 100% { transform: rotate(0deg); } 58% { transform: rotate(2.5deg); } 67%, 72% { transform: rotate(-12deg); } }
@keyframes f-soufflet-bas-repos { 0%, 52%, 88%, 100% { transform: rotate(0deg); } 58% { transform: rotate(-2.5deg); } 67%, 72% { transform: rotate(12deg); } }
@keyframes f-flammes-souffle-repos { 0%, 56%, 92%, 100% { transform: scale(1, 1); } 66%, 76% { transform: scale(1.08, 1.32); } }
@keyframes f-eclat-souffle-repos { 0%, 56%, 92%, 100% { opacity: .12; transform: scale(.96, .92); } 66%, 76% { opacity: .92; transform: scale(1.04, 1.08); } }
@keyframes f-soufflet-cuir-travail { 0%, 34%, 88%, 100% { transform: scale(1, 1); } 42% { transform: scale(1, 1.1); } 54%, 62% { transform: scale(1, .48); } }
@keyframes f-soufflet-haut-travail { 0%, 34%, 88%, 100% { transform: rotate(0deg); } 42% { transform: rotate(3deg); } 54%, 62% { transform: rotate(-13.5deg); } }
@keyframes f-soufflet-bas-travail { 0%, 34%, 88%, 100% { transform: rotate(0deg); } 42% { transform: rotate(-3deg); } 54%, 62% { transform: rotate(13.5deg); } }
@keyframes f-flammes-souffle-travail { 0%, 38%, 90%, 100% { transform: scale(1.04, 1.12); } 54%, 66% { transform: scale(1.1, 1.38); } }
@keyframes f-eclat-souffle-travail { 0%, 38%, 90%, 100% { opacity: .38; transform: scale(1, 1); } 54%, 66% { opacity: 1; transform: scale(1.06, 1.12); } }
@keyframes f-braise { 0%, 78% { opacity: 0; transform: none; } 80% { opacity: 1; } 100% { opacity: 0; transform: translate(1.5%, -14%); } }
@keyframes f-fumee { 0% { opacity: 0; transform: none; } 30% { opacity: 1; } 100% { opacity: 0; transform: translate(1%, -4%); } }
@keyframes f-coule { from { transform: translateX(-101%); } to { transform: none; } }
@keyframes f-reflet { from { transform: translateX(-120%); } to { transform: translateX(360%); } }
@keyframes f-goutte { 0% { opacity: 1; transform: none; } 100% { opacity: 0; transform: translateY(180%) scaleY(1.4); } }
@keyframes f-nait { from { transform: scale(.2, .1); } to { transform: none; } }
@keyframes f-ecrase { 0%, 60% { transform: none; } 63% { transform: scale(1.1, .84); } 72% { transform: scale(.97, 1.04); } 82%, 100% { transform: none; } }
@keyframes f-ramasse { 0% { transform: translate(5.71%, 35.10%) rotate(193deg); } 24% { transform: translate(4.8%, 31.5%) rotate(185deg); } 52% { transform: translate(1.2%, 14%) rotate(206deg); } 82% { transform: translate(-.6%, -2.5%) rotate(256deg); } 100% { transform: rotate(250deg); } }
@keyframes f-penche { 0%, 100% { transform: none; } 30% { transform: translate(-6%, 5%) rotate(-10deg) scale(1.03, .95); } 58% { transform: translate(-2%, 1.5%) rotate(-3deg) scale(.98, 1.03); } 84% { transform: translate(1%, -2.5%) rotate(3deg) scale(.99, 1.02); } }
@keyframes f-ombre-leve { from { opacity: 1; } to { opacity: 0; } }
@keyframes f-repose-marteau { 0% { transform: rotate(235deg); } 35% { transform: translate(1.2%, 14%) rotate(205deg); } 74% { transform: translate(5.2%, 33.8%) rotate(187deg); } 90% { transform: translate(5.71%, 35.4%) rotate(194.5deg); } 100% { transform: translate(5.71%, 35.10%) rotate(193deg); } }
@keyframes f-repose-perso { 0%, 100% { transform: none; } 45% { transform: translate(-5%, 4.5%) rotate(-8deg) scale(1.02, .96); } 75% { transform: translate(-2.5%, 2%) rotate(-4deg); } }
@keyframes f-ombre-pose { from { opacity: 0; } to { opacity: 1; } }
@keyframes f-frappe { 0% { transform: rotate(250deg); } 42% { transform: rotate(262deg); } 62% { transform: rotate(190deg); } 70% { transform: rotate(199deg); } 100% { transform: rotate(250deg); } }
@keyframes f-gerbe { 0%, 30% { opacity: 0; transform: scale(.35); } 31% { opacity: 1; transform: scale(.5); } 44% { opacity: 0; transform: scale(1.25); } 100% { opacity: 0; } }
@keyframes f-gerbe-une { 0% { opacity: 0; transform: scale(.4); } 15% { opacity: 1; } 100% { opacity: 0; transform: scale(1.4); } }
@keyframes f-elan { 0%, 100% { transform: none; } 42% { transform: translateY(-3%) rotate(2deg); } 62% { transform: translateY(1.5%) rotate(-4deg) scale(1.03, .97); } 75% { transform: none; } }
@keyframes f-sefface { to { opacity: 0; } } @keyframes f-apparait { to { opacity: 1; } }
@keyframes f-descente { 0% { transform: none; opacity: 1; } 16% { transform: scale(1.08, .9); opacity: 1; } 42% { transform: translate(-26%, -12%) rotate(-6deg) scale(1.18, 1.24); opacity: 1; } 78% { transform: translate(-48%, 216%) rotate(3deg) scale(1.96, 1.62); opacity: 1; } 90% { transform: translate(-48%, 208%) rotate(-1deg) scale(1.8, 1.94); opacity: 1; } 100% { transform: translate(-48%, 214%) scale(1.85, 1.85); opacity: 1; } }
/* ses lunettes de forge : relevées sur le front au repos ; quand il crée vraiment, il les fait glisser sur ses yeux
   (400 ms, un petit rebond en arrivant), elles y restent tant qu'il travaille, puis il les relève à la fin */
.lunettes { transform-box: view-box; transform-origin: 50px 28.6px; transition: transform .4s cubic-bezier(.3, 1.35, .55, 1); }
/* posées : un peu plus haut que le centre des yeux au repos, et un peu plus grandes, pour couvrir les yeux même levés
   (il réfléchit, le regard vers le haut, en 2D comme en relief) et déportés sur le côté */
.forge-lunettes .lunettes { transform: translateY(15.1px) scale(1, 1.55); }
/* le pont entre les verres : invisible quand les lunettes sont relevées sur le front, il apparaît seulement une fois posées,
   pour que les yeux ne dépassent pas entre les deux verres quand le regard part sur le côté */
.pont-lunettes { opacity: 0; transition: opacity .15s .25s; }
.forge-lunettes .pont-lunettes { opacity: 1; }
body.cachee .pont-lunettes { transition: none; }
body.cachee .lunettes { transition: none; }
/* mode calme : une image fixe de l'état (lunettes posées sur les yeux pendant le travail, sans glisser) */
body.moins-animations .lunettes, body.moins-animations .pont-lunettes { transition: none !important; }
/* onglet caché ou traversée de tente : aucune animation ne tourne dans la forge */
body.cachee #forge, body.cachee #forge *, body.traversee #forge, body.traversee #forge * { animation-play-state: paused !important; }
body.cachee #forge, body.cachee #forge * { transition: none !important; }
/* mode calme : une image fixe de l'état (flammes nettes et fixes, le métal reste dans la goulotte pendant le travail) */
body.moins-animations #forge, body.moins-animations #forge * { animation: none !important; transition: none !important; }
body.moins-animations .f-travail .f-metal { transform: none; } body.moins-animations .f-travail .f-marteau { transform: rotate(250deg); } body.moins-animations .f-travail .f-ombre-marteau { opacity: 0; }
body.moins-animations .f-travail .f-souffle-flammes { transform: scale(1.06, 1.24); } body.moins-animations .f-travail .f-eclat-souffle { opacity: .55; }
@media (prefers-reduced-motion: reduce) { #forge, #forge * { animation: none !important; transition: none !important; } .f-travail .f-metal { transform: none; } .f-travail .f-marteau { transform: rotate(250deg); } .f-travail .f-ombre-marteau { opacity: 0; } .f-travail .f-souffle-flammes { transform: scale(1.06, 1.24); } .f-travail .f-eclat-souffle { opacity: .55; } }
.autour.forge-attente { opacity: 0; pointer-events: none; }
.autour.forge-marche { transform-origin: 50% 100%; }
body.moins-animations .autour.forge-attente { opacity: 1; pointer-events: auto; }
@media (prefers-reduced-motion: reduce) { .autour.forge-attente { opacity: 1; pointer-events: auto; } }
`;

const OUTILS = { forge_espace: 1, forge_brouillon: 1, forge_tester: 2, forge_installer: 3 };     // l'étape de la création qu'ils marquent
const TRAVAIL = ["reflechit", "ecrit", "navigue"];
const EVENEMENT_TRAVAIL = "forgeron:travail";     // CustomEvent de la bulle de dialogue (Flamou Design), detail { phase: "debut" | "fin", nom }
const OUBLI = 20 * 60e3;          // une création sans nouvelle depuis 20 minutes est abandonnée : la pièce refroidit et s'en va

export function forge(o) {
  const { E, etatDe, place, surCreation, surDescente } = o;
  if (!document.getElementById("style-forge")) document.head.insertAdjacentHTML("beforeend", `<style id="style-forge">${STYLE}</style>`);
  let chantier = null;      // la création en cours : { ids, etape (1 à 3 ; 4 : installé), groupe, vu }
  let cle = "", racine = null, fin = 0, ecoute = null, pieces = "", demande = false, preced = "", pose = 0;     // demande : travail annoncé par la bulle ; pose : retour du marteau au sol
  const sansMouvement = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  function finirChantier() {
    if (ecoute) { ecoute.zone.removeEventListener("animationend", ecoute.fn); ecoute = null; }
    clearTimeout(fin); fin = 0; chantier = null; appliquer();
  }

  function etat() {
    const e = etatDe("forgeron");
    if (e === "dort" || e === "pause") return "dort";
    if (!chantier) return demande ? "travail" : "repos";
    if (chantier.etape === 4) return "fini";
    return TRAVAIL.includes(e) ? "travail" : "attente";
  }

  // Les classes changent, rien n'est redessiné (sauf les pièces, quand la création change d'agents).
  function appliquer() {
    if (!racine?.isConnected || !racine.firstChild) { document.body.classList.remove("forge-lunettes"); return; }
    if (chantier && chantier.etape < 4 && Date.now() - chantier.vu > OUBLI) chantier = null;
    const e = etat(), ids = chantier ? (chantier.ids.length ? chantier.ids : ["?"]).slice(0, 3) : [];
    if (e === "travail") { if (pose) { clearTimeout(pose); pose = 0; } }
    else if (preced === "travail" && !document.hidden) {
      if (pose) clearTimeout(pose);
      pose = setTimeout(() => { pose = 0; racine?.classList.remove("f-repose"); }, 1000);
    }
    preced = e;
    racine.className = "f-" + e + (chantier ? " f-e" + Math.min(chantier.etape, 3) : "") + (pose ? " f-repose" : "");
    // les lunettes sur les yeux tant qu'il crée : au travail, ou en attente de ta réponse au milieu d'une création
    document.body.classList.toggle("forge-lunettes", e === "travail" || (e === "attente" && !!chantier));
    if (ids.join() !== pieces) { pieces = ids.join(); racine.querySelector(".f-pieces").innerHTML = ids.map((id, i) => piece(id, i, ids.length)).join(""); }
    if (e === "fini" && !fin) {
      const zone = racine.querySelector(".f-pieces"), cibles = chantier.ids.slice();
      if (sansMouvement() || !zone) {
        fin = setTimeout(() => { cibles.forEach((id) => surDescente?.(id, null)); finirChantier(); }, 80);
      } else {
        const restants = new Set(cibles.filter((id) => id && id !== "?"));
        const surFin = (ev) => {
          if (ev.animationName !== "f-descente") return;
          const p = ev.target, id = p.dataset?.agent, r = p.getBoundingClientRect();
          p.style.opacity = "0";
          restants.delete(id);
          if (id && id !== "?") surDescente?.(id, { x: r.left + r.width / 2, y: r.bottom, largeur: r.width });
          if (!restants.size) finirChantier();
        };
        zone.addEventListener("animationend", surFin);
        ecoute = { zone, fn: surFin };
        const filet = () => {
          fin = setTimeout(() => {
            if (document.hidden || document.body.classList.contains("cachee") || document.body.classList.contains("traversee")) {
              document.addEventListener("visibilitychange", filet, { once: true });
              return;
            }
            restants.forEach((id) => surDescente?.(id, null));
            finirChantier();
          }, 5500);
        };
        fin = -1;
        if (document.hidden) document.addEventListener("visibilitychange", filet, { once: true }); else filet();
      }
    }
  }

  // Où elle se pose, d'après le feu : en bas à gauche sur PC, à gauche sous le feu (au-dessus des tentes) sur téléphone.
  // w, dy, e, large : la largeur, le pied de la scène et l'échelle du campement (campement.js) ; z : sa profondeur.
  function placer(el, { w, dy, e, large, z }) {
    racine = el;
    if (!el) return;
    if (!E.agents.forgeron) { if (el.firstChild) { el.innerHTML = ""; cle = pieces = ""; } return; }
    let L, s, gauche, haut, t;
    if (large) {
      // Au premier plan, en bas à gauche : la forge et le Forgeron grandissent ensemble (jusqu'à 1,42 fois), pour que le Forgeron
      // soit un peu plus grand que les agents du devant du feu. L'ensemble se pose contre le bord gauche, sous la tente de gauche,
      // et descend aussi bas que possible : son nom reste au-dessus du bas de la place du feu, donc au-dessus du panneau du bas.
      // S'il touche alors un agent du cercle, la tente de gauche ou son panneau, il rétrécit juste ce qu'il faut.
      const place = el.parentElement, rp = place.getBoundingClientRect(), bas = place.clientHeight;
      const obstacles = [...place.querySelectorAll("#cercle .autour, #tentes .tente")].filter((o) => o.offsetWidth).map((o) => o.getBoundingClientRect());
      const marge = 4, sousNom = 24 * e;                      // air au bord gauche ; le nom sous le Forgeron, et un peu d'air
      // L'herbe libre en bas à gauche, sous la place du feu, à gauche du panneau du bas : la forge peut y descendre si elle y tient en entier.
      const vue = place.closest(".veillee") || place, basVue = vue.getBoundingClientRect().bottom;
      const basPanneau = document.querySelector(".bas-feu");
      const gauchePanneau = basPanneau && basPanneau.offsetWidth ? basPanneau.getBoundingClientRect().left : Infinity;
      const K0 = 1.42;
      const pose = (K) => {
        const Lk = 240 * e * K, sk = Lk / VB[2], tk = 1.55 * 46 * e * K;
        const g = marge - (SOUFFLET - VB[0]) * sk;             // le soufflet dépasse un peu à gauche du dessin
        const droite = rp.left + g + Lk;                       // le bord droit du dessin de la forge
        const basCible = droite <= gauchePanneau ? basVue - rp.top - 6 : bas;   // tout à gauche du panneau du bas : on descend jusqu'en bas
        const h = basCible - sousNom - (SOL_FORGERON - VB[1]) * sk;
        return { Lk, sk, tk, g, h };
      };
      const gene = ({ sk, tk, g, h }) => {
        // la partie droite de la forge (enclume, Forgeron, râtelier) est ce qui peut toucher un agent : du tonneau au râtelier
        const boite = { l: rp.left + g + (140 - VB[0]) * sk, r: rp.left + g + (312 - VB[0]) * sk, t: rp.top + h + (60 - VB[1]) * sk, b: rp.top + h + (SOL_FORGERON - VB[1]) * sk + tk * 0.05 };
        const tout = { l: rp.left + g, r: rp.left + g + (312 - VB[0]) * sk, t: rp.top + h + (0 - VB[1]) * sk, b: boite.b };
        return obstacles.some((o) => (o.left < boite.r && o.right > boite.l && o.top < boite.b && o.bottom > boite.t)
          || (o.left < tout.r && o.right > tout.l && o.top < tout.b && o.bottom > tout.t && o.left < rp.left + w / 2 && o.bottom < rp.top + h + (120 - VB[1]) * sk));
      };
      let K = K0, q = pose(K);
      for (let i = 0; i < 12 && K > 1 && gene(q); i++) { K -= 0.035; q = pose(K); }
      L = q.Lk; s = q.sk; t = Math.round(q.tk); gauche = Math.round(q.g); haut = Math.round(q.h);
    } else {
      // Téléphone : en bas à gauche, sous les agents du feu, dans l'espace à gauche de la tente de la bande, au-dessus du panneau mémoire.
      // Le soufflet reste entier contre le bord gauche ; le nom du Forgeron reste au-dessus du panneau. Si la place à gauche de la tente
      // est étroite, la forge et le Forgeron rétrécissent juste ce qu'il faut pour ne rien toucher ; s'il y a de la place, ils grandissent un peu (jusqu'à 1,12 fois).
      const place = el.parentElement, rp = place.getBoundingClientRect();
      const tentes = [...document.querySelectorAll("#bande-tentes .tente")].filter((o) => o.offsetWidth).map((o) => o.getBoundingClientRect());
      const carte = document.querySelector(".carte-attente");
      const marge = 6, L0 = 228 * e;
      const gaucheSoufflet = rp.left + marge;
      const droiteMax = (tentes.length ? Math.min(...tentes.map((o) => o.left)) : rp.right) - marge;
      const basNom = (carte && carte.offsetHeight ? carte.getBoundingClientRect().top : rp.bottom + 100) - marge;
      const facteur = (312 - SOUFFLET) / VB[2];
      L = Math.max(90, Math.min(L0 * 1.12, (droiteMax - gaucheSoufflet) / facteur));
      s = L / VB[2];
      gauche = Math.round(gaucheSoufflet - rp.left - (SOUFFLET - VB[0]) * s);
      haut = Math.round(basNom - rp.top - 24 - (SOL_FORGERON - VB[1]) * s);
      t = Math.round(1.55 * 46 * e * (L / L0));
    }
    const k = [gauche, haut, Math.round(L), t].join();
    el.style.cssText = `left:${gauche}px;top:${haut}px;width:${Math.round(L)}px;height:${Math.round(VB[3] * s)}px;z-index:${z}`;
    if (k !== cle) {
      cle = k; pieces = "";
      const svg = (classe, corps) => `<svg class="f-couche ${classe}" viewBox="${VB.join(" ")}" aria-hidden="true">${corps}</svg>`;
      el.innerHTML = `<span class="f-lueur" style="left:${Math.round((69 - VB[0]) * s - L * 0.55)}px;top:${Math.round((100 - VB[1]) * s - L * 0.42)}px;width:${Math.round(L * 1.1)}px;height:${Math.round(L * 0.84)}px"></span>`
        + svg("f-chaud f-sol", SOL) + svg("f-fond", FOND) + svg("f-chaud", CHAUD) + svg("f-flammes", FLAMMES) + svg("f-braise", BRAISE) + svg("f-fumee", FUMEE)
        + '<span class="f-coulee"><i class="f-metal"></i><i class="f-reflet"></i></span><span class="f-goutte"></span>'
        + place("forgeron", Math.round((246 - VB[0]) * s - t / 2), Math.round((189 - VB[1]) * s - t), t, 5, " forge-perso")
        + svg("f-devant", tonneau(150, 158, 0.9) + enclume(190, 154)) + '<span class="f-pieces"></span>' + svg("f-ombre-marteau", OMBRE_MARTEAU) + svg("f-marteau", MARTEAU)
        + svg("f-etincelles a", gerbe(FRAPPE[0], FRAPPE[1], 34, 14, 3)) + svg("f-etincelles b", gerbe(FRAPPE[0], FRAPPE[1], 30, 12, 8));
    }
    appliquer();
  }

  // Ce qui arrive en direct (app.js) : les outils du Forgeron, et l'état de l'équipe (un agent vraiment installé).
  function evenement(d) {
    if (d.type === "outil" && d.auteur === "agent:forgeron") {
      let x;
      try { x = JSON.parse(d.texte || "{}"); } catch (err) { return; }
      const etape = OUTILS[x.nom], id = x.agent ? String(x.agent) : "";
      if (!etape || x.etat !== "debut") return;
      if (id && E.agents[id]) return;                       // il retouche un agent qui existe déjà : ce n'est pas une création
      if (!id && !chantier && x.nom !== "forge_espace") return;
      if (!chantier || chantier.etape === 4) chantier = { ids: [], etape: 0, groupe: false };
      if (id && !chantier.ids.includes(id)) chantier.ids.push(id);
      chantier.etape = Math.max(chantier.etape, etape);
      chantier.groupe ||= x.nom === "forge_espace" || (x.nom === "forge_installer" && !id);
      chantier.vu = Date.now();
      appliquer();
    } else if (d.type === "etat") {
      const agents = d.agents || {};
      if (chantier && chantier.etape < 4 && chantier.ids.length && chantier.ids.every((id) => agents[id])) {
        chantier.etape = 4;
        surCreation?.(chantier.ids.slice());
      }
      if (chantier && chantier.etape === 4 && chantier.ids.length && chantier.ids.every((id) => TRAVAIL.includes(agents[id]) || agents[id] === "attend")) {
        finirChantier();
        return;
      }
      if (chantier && chantier.etape < 4 && ["dort", "pause"].includes(agents.forgeron)) chantier = null;
      appliquer();
    }
  }

  // La bulle de dialogue du Forgeron (Flamou Design) peut annoncer le début et la fin de sa création ; l'événement remonte jusqu'à document.
  // La source principale reste la forge elle-même (ses outils, ses classes f-e1…f-fini) ; les lunettes suivent la classe forge-lunettes posée sur body,
  // qui survit au redessin du Forgeron quand la forge change de taille.
  document.addEventListener(EVENEMENT_TRAVAIL, (ev) => {
    const phase = ev.detail?.phase;
    if (phase !== "debut" && phase !== "fin") return;
    demande = phase === "debut";
    appliquer();
  });

  return { placer, evenement };
}

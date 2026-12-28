// Avatars en relief WebGL (3D + 4D feutrée) sans bibliothèque, avec repli SVG 2D.
import { DESSINS, ECHELLES } from "/s/avatars.js";

const { sin, cos, min, max, abs, sqrt, exp, floor, random, PI } = Math;
const IPS = 24, MARGE = 1.2, N = 65, DOMAINE = [-2, 102], RASTER = 128, CLE = "avatars-3d", PLANCHE = 2048;

const YEUX = {
  ovales: { x: [40, 60], y: 52, rx: 5, ry: 8.5 },
  ronds: { x: [39, 61], y: 52, rx: 6, ry: 6 },
  grands: { x: [39, 61], y: 51, rx: 6.5, ry: 10, reflet: 1 },
  points: { x: [38, 62], y: 53, rx: 3.8, ry: 3.8 },
  ecartes: { x: [33, 67], y: 52, rx: 4.6, ry: 7.5 },
  serres: { x: [44, 56], y: 52, rx: 4.2, ry: 9 },
};

const FORMES_4D = { tesseract: 0, cellules16: 1, cellules24: 2, glome: 3, cellules5: 4, duocylindre: 5, clifford: 6,
  etoile4d: 7, spheretore: 8, berlingot4d: 9, hypergoutte: 10, haricot4d: 11, baie120: 12, klein: 13 };
let ips = IPS, minuteur = 0;
let gl = null, prog = null, loc = {}, prog4d = null, loc4d = {}, vbo4d = null, toile = null, planche = PLANCHE;
const maillages = new Map(), avatars = new Map(), cerveaux = new Map();
let numImage = 0, idPhase = 0;
let obsVisible = null, obsPage = null, boucle = 0, dernier = 0, actif = false, aChercher = false;
const lot3d = [], lot4d = [];

const estMobile = () => matchMedia("(pointer: coarse)").matches || window.innerWidth <= 768;
const calme = () => document.body.classList.contains("moins-animations") || matchMedia("(prefers-reduced-motion: reduce)").matches;
const pause = () => document.hidden || document.body.classList.contains("cachee") || document.body.classList.contains("traversee");
const ecouteurs = (oui) => {
  const m = oui ? "addEventListener" : "removeEventListener", p = oui ? { passive: true } : undefined;
  document[m]("visibilitychange", relancer);
  document[m]("pointermove", suivreSouris, p);
  document.documentElement[m]("pointerleave", oublierSouris);
  document[m]("pointerdown", toucher, p);
};

export function preference3D() {
  try { return localStorage.getItem(CLE) !== "0"; } catch (e) { return true; }
}

export function regler3D(oui) {
  try { localStorage.setItem(CLE, oui ? "1" : "0"); } catch (e) {}
  if (oui) return demarrer3D();
  arreter();
  return false;
}

export function demarrer3D() {
  if (actif) return true;
  if (!preference3D() || !initialiserGL()) return false;
  actif = true;
  obsVisible = new IntersectionObserver((entrees) => {
    for (const e of entrees) { const f = avatars.get(e.target); if (f) { f.visible = e.isIntersecting; f.sale = true; } }
    relancer();
  }, { rootMargin: "40px" });
  obsPage = new MutationObserver(() => { aChercher = true; relancer(); });
  obsPage.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  ecouteurs(true);
  chercher();
  relancer();
  return true;
}

function arreter() {
  actif = false;
  cancelAnimationFrame(boucle); clearTimeout(minuteur); boucle = 0;
  obsVisible?.disconnect(); obsPage?.disconnect();
  ecouteurs(false);
  for (const [el, f] of avatars) { f.toile.remove(); el.classList.remove("en-3d"); }
  avatars.clear();
  if (gl) gl.getExtension("WEBGL_lose_context")?.loseContext();
  gl = null; prog = null; prog4d = null; vbo4d = null; toile = null; maillages.clear();
}

// --- WebGL ---

const VS = `attribute vec3 aPos,aNorm,aUv;uniform mat4 uMvp;uniform mat3 uNorm;varying vec3 vN;varying vec2 vUv;varying float vSdf,vAvant;void main(){vN=uNorm*aNorm;vAvant=aNorm.z;vUv=aUv.xy;vSdf=aUv.z;gl_Position=uMvp*vec4(aPos,1.);}`;

const FS = `#extension GL_OES_standard_derivatives : enable
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec3 vN;varying vec2 vUv;varying float vSdf,vAvant;uniform vec3 uC;uniform vec4 uO1,uO2;uniform float uR,uRf,uOv;vec2 lo(vec4 o,vec2 p){vec2 q=p-o.xy;float c=cos(uR),s=sin(uR);return vec2(c*q.x+s*q.y,-s*q.x+c*q.y)/o.zw;}float om(vec2 q){float e=length(q)-1.,w=fwidth(e)+1e-4;return 1.-smoothstep(-w,w,e);}float rm(vec4 o,vec2 p){vec2 c=o.xy+vec2(2.2,-4.*uOv);float e=length((p-c)/vec2(2.2,2.2*uOv))-1.,w=fwidth(e)+1e-4;return(1.-smoothstep(-w,w,e))*step(.3,uOv);}void main(){vec2 q1=lo(uO1,vUv),q2=lo(uO2,vUv);float b=clamp(vSdf/(fwidth(vSdf)+1e-4)+.5,0.,1.);if(b<=0.)discard;vec3 n=normalize(vN);float a1=om(q1),a2=om(q2),y=max(a1,a2)*step(0.,vAvant);vec2 q=a1>a2?q1:q2;vec3 base=pow(uC,vec3(2.2)),L=normalize(vec3(-.35,.55,.8)),H=normalize(L+vec3(0.,0.,1.)),corps=base*(mix(.42,.56,.5+.5*n.y)+.62*max(dot(n,L)*.85+.15,0.)),ne=normalize(n+.9*vec3(q.x,-q.y,0.)),noir=vec3(.008)+vec3(.55)*pow(max(dot(ne,H),0.),110.),c=mix(corps,noir,y);if(uRf>.5&&vAvant>0.)c=mix(c,vec3(1.),max(rm(uO1,vUv),rm(uO2,vUv)));gl_FragColor=vec4(pow(c,vec3(1./2.2))*b,b);}`;

const VS4D = `attribute vec2 aQ;varying vec2 vQ;void main(){vQ=aQ;gl_Position=vec4(aQ,.0,1.);}`;
const FS4D = `#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 vQ;uniform int uF;uniform float uT,uR,uRf,uOv,uDy;uniform mat3 uR3;uniform vec3 uE,uC;uniform vec4 uO1,uO2;vec2 r2(vec2 v,float a){float c=cos(a),s=sin(a);return vec2(c*v.x-s*v.y,s*v.x+c*v.y);}float smin(float a,float b,float k){float h=clamp(.5+.5*(b-a)/k,.0,1.);return mix(b,a,h)-k*h*(1.-h);}float sx3(float a,float b,float c,float k){float m=max(max(a,b),c);return m+log(exp(k*(a-m))+exp(k*(b-m))+exp(k*(c-m)))/k;}vec3 lp(vec3 q){return(uR3*(q-vec3(.0,uDy-.8,.0)))/uE+vec3(.0,-.8,.0);}float s4(vec3 q3){vec3 u=lp(q3);float ws=.20*sin(uT*.65);vec4 p=vec4(u*1.15,ws);p.xw=r2(p.xw,uT*.78);p.zw=r2(p.zw,uT*.54+.55);p.yw=r2(p.yw,.34*sin(uT*.45));float d=1e3;if(uF==0){vec4 a=abs(p),q=a-.62;d=length(max(q,.0))+min(max(max(q.x,q.y),max(q.z,q.w)),.0)-.21;float h1=max(a.x,a.y),l1=min(a.x,a.y),h2=max(a.z,a.w),l2=min(a.z,a.w);float seam=clamp((max(h1,h2)-max(min(h1,h2),max(l1,l2)))/.26,.0,1.);d=(d-.065*seam*seam*(3.-2.*seam))*.88;}else if(uF==1){vec4 s=sqrt(p*p+.014);d=(.5*(s.x+s.y+s.z+s.w)-.96)*.92;}else if(uF==2){vec4 a=sqrt(p*p+.008)*.7071;float s0=a.x+a.y,s1=a.x+a.z,s2=a.x+a.w,s3=a.y+a.z,s4=a.y+a.w,s5=a.z+a.w;float m=max(max(max(s0,s1),max(s2,s3)),max(s4,s5));d=(m+log(exp(20.*(s0-m))+exp(20.*(s1-m))+exp(20.*(s2-m))+exp(20.*(s3-m))+exp(20.*(s4-m))+exp(20.*(s5-m)))/20.-.96)*.90;}else if(uF==3){vec4 g=vec4(u*1.15,.0);d=length(g-vec4(.0,.0,.0,.34*sin(uT)))-.76;d=smin(d,length(g-vec4(.82*cos(uT),.34*sin(2.*uT),.18*sin(uT),.42*sin(uT)))-.44,.30);d=smin(d,length(g-vec4(-.70*sin(uT+.6),.72*cos(uT),.18*cos(uT),.40*sin(uT+1.5)))-.42,.30);d=smin(d,length(g-vec4(.44*sin(uT+2.),-.72*sin(uT),.24*cos(uT),.40*cos(uT+.9)))-.41,.30);d=smin(d,length(g-vec4(-.78*cos(uT+1.2),-.30*cos(2.*uT),-.18*sin(uT),.42*cos(uT+2.2)))-.43,.30);d*=.88;}else if(uF==4){float n0=p.w,n1=.9682*p.z-.25*p.w,n2=.9129*p.y-.3227*p.z-.25*p.w;float n3=.7906*p.x-.4564*p.y-.3227*p.z-.25*p.w,n4=-.7906*p.x-.4564*p.y-.3227*p.z-.25*p.w;float m=max(max(max(n0,n1),max(n2,n3)),n4);d=(m+log(exp(8.5*(n0-m))+exp(8.5*(n1-m))+exp(8.5*(n2-m))+exp(8.5*(n3-m))+exp(8.5*(n4-m)))/8.5-.62)*.90;}else if(uF==5){vec2 q=vec2(length(p.xy)-.68,length(p.zw)-.64);d=(length(max(q,.0))+min(max(q.x,q.y),.0)-.22)*.92;}else if(uF==6){d=(length(vec2(length(p.xy)-.42,length(p.zw)-.42))-.56)*.92;}else if(uF==7){vec4 s=vec4(u*1.15,.22*sin(uT*.7));s.xw=r2(s.xw,.55*sin(uT*.78));s.yw=r2(s.yw,.55*cos(uT*.54));float ang=atan(s.y,s.x);vec2 q=vec2(length(s.xy)-(.72+.22*cos(5.*ang)),length(s.zw)-.58);d=(length(max(q,.0))+min(max(q.x,q.y),.0)-.16)*.65;}else if(uF==8){d=(length(vec3(length(p.xw)-.52,p.y,p.z))-.54)*.92;}else if(uF==9){float dxy=sx3(p.y,-.866*p.x-.5*p.y,.866*p.x-.5*p.y,11.)-.58;float dzw=sx3(p.w,-.866*p.z-.5*p.w,.866*p.z-.5*p.w,11.)-.58;float m=max(dxy,dzw);d=(m+log(exp(10.*(dxy-m))+exp(10.*(dzw-m)))/10.-.14)*.88;}else if(uF==10){d=smin(length(p-vec4(.0,-.26,.0,.0))-.78,length(p-vec4(.0,.24,.0,.0))-.52,.28);d=smin(d,length(p-vec4(.0,.68,.0,.0))-.28,.22)*.92;}else if(uF==11){d=smin(length(p-vec4(-.54,.18,.0,.34))-.58,length(p-vec4(.0,-.18,.0,.0))-.58,.30);d=smin(d,length(p-vec4(.54,.18,.0,-.34))-.58,.30)*.90;}else if(uF==12){vec4 a=sqrt(p*p+.004);float g0=.5*(a.y+1.618*a.z+.618*a.w),g1=.5*(a.x+1.618*a.y+.618*a.z),g2=.5*(1.618*a.x+.618*a.y+a.w);float m=max(max(max(a.x,a.y),max(a.z,a.w)),max(max(g0,g1),g2));d=(m+log(exp(16.*(a.x-m))+exp(16.*(a.y-m))+exp(16.*(a.z-m))+exp(16.*(a.w-m))+exp(16.*(g0-m))+exp(16.*(g1-m))+exp(16.*(g2-m)))/16.-.94)*.90;}else{d=length(p-vec4(.0,-.14,.0,.0))-.72;for(int i=0;i<8;i++){float a=float(i)*.7854;vec4 c=vec4(.66*sin(a),.20+.64*cos(a),.22*sin(2.*a),.28*sin(a+.5));d=smin(d,length(p-c)-(c.y>.15?.36:.44),.24);}d*=.88;}return d*(min(uE.x,uE.y)/1.15);}vec2 lO(vec4 o,vec2 p){vec2 q=p-o.xy;float c=cos(uR),s=sin(uR);return vec2(c*q.x+s*q.y,-s*q.x+c*q.y)/o.zw;}float oM(vec2 q){return 1.-smoothstep(.92,1.04,length(q));}float rM(vec4 o,vec2 p){vec2 c=o.xy+vec2(2.2,-4.*uOv);return(1.-smoothstep(.85,1.05,length((p-c)/vec2(2.2,2.2*uOv))))*step(.3,uOv);}void main(){vec3 ro=vec3(.0,.04,3.6);vec3 rd=normalize(vec3(vQ*1.12,-3.25));float b=dot(ro,rd),disc=b*b-(dot(ro,ro)-1.52*1.52);if(disc<.0)discard;float sd=sqrt(disc),t=max(.0,-b-sd),tmax=-b+sd,hit=-1.;for(int i=0;i<28;i++){float h=s4(ro+rd*t);if(h<.004){hit=t;break;}t+=h;if(t>tmax)break;}if(hit<.0)discard;vec3 pos=ro+rd*hit;vec2 e=vec2(.004,-.004);vec3 n=normalize(e.xyy*s4(pos+e.xyy)+e.yyx*s4(pos+e.yyx)+e.yxy*s4(pos+e.yxy)+e.xxx*s4(pos+e.xxx));vec3 loc3=lp(pos);vec2 uv=vec2(loc3.x*50.+50.,52.-loc3.y*50.);float devant=step(.05,loc3.z);vec2 q1=lO(uO1,uv),q2=lO(uO2,uv);float a1=oM(q1),a2=oM(q2),yeux=max(a1,a2)*devant;vec2 q=a1>a2?q1:q2;vec3 base=pow(uC,vec3(2.2));vec3 L=normalize(vec3(-.35,.55,.8));vec3 H=normalize(L+vec3(.0,.0,1.));float lum=mix(.42,.56,.5+.5*n.y)+.62*max(dot(n,L)*.85+.15,.0);float velours=pow(1.-max(dot(n,-rd),.0),2.5)*.12;vec3 corps=base*(lum+velours);vec3 ne=normalize(n+.9*vec3(q.x,-q.y,.0));vec3 noir=vec3(.008)+vec3(.55)*pow(max(dot(ne,H),.0),110.);vec3 c=mix(corps,noir,yeux);if(uRf>.5 && devant>.5)c=mix(c,vec3(1.),max(rM(uO1,uv),rM(uO2,uv)));c=pow(max(c,.0),vec3(1./2.2));gl_FragColor=vec4(c,1.);}`;

function initialiserGL() {
  try {
    planche = estMobile() ? 1024 : PLANCHE;
    toile = document.createElement("canvas");
    toile.width = planche; toile.height = 256;
    gl = toile.getContext("webgl", { alpha: true, antialias: false, depth: true, premultipliedAlpha: true,
      preserveDrawingBuffer: false, powerPreference: "low-power" });
    if (!gl || !gl.getExtension("OES_standard_derivatives")) throw new Error("WebGL indisponible");
    const lier = (vs, fs) => {
      const sh = (type, src) => {
        const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
        return s;
      };
      const p = gl.createProgram();
      gl.attachShader(p, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs));
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
      return p;
    };
    prog = lier(VS, FS);
    for (const n of ["aPos", "aNorm", "aUv"]) loc[n] = gl.getAttribLocation(prog, n);
    for (const n of ["uMvp", "uNorm", "uC", "uO1", "uO2", "uR", "uRf", "uOv"]) loc[n] = gl.getUniformLocation(prog, n);
    prog4d = lier(VS4D, FS4D);
    loc4d.aQ = gl.getAttribLocation(prog4d, "aQ");
    for (const n of ["uF", "uT", "uR3", "uE", "uDy", "uC", "uO1", "uO2", "uR", "uRf", "uOv"]) loc4d[n] = gl.getUniformLocation(prog4d, n);
    vbo4d = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, vbo4d);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enable(gl.DEPTH_TEST); gl.enable(gl.SCISSOR_TEST); gl.clearColor(0, 0, 0, 0);
    toile.addEventListener("webglcontextlost", (e) => { e.preventDefault(); if (e.target === toile) arreter(); });
    return true;
  } catch (e) {
    gl = null; prog = null; prog4d = null; vbo4d = null; toile = null;
    return false;
  }
}

// --- maillage d'une forme ---

async function calculerMaillage(forme) {
  const [a, b] = DOMAINE, t = b - a;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${RASTER}" height="${RASTER}" viewBox="${a} ${a} ${t} ${t}"><g fill="#fff" stroke="#fff">${DESSINS[forme]}</g></svg>`;
  const img = new Image();
  img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  await img.decode();
  const c = document.createElement("canvas"); c.width = c.height = RASTER;
  const ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(img, 0, 0);
  const px = ctx.getImageData(0, 0, RASTER, RASTER).data, dedans = new Uint8Array(RASTER * RASTER);
  for (let i = 0; i < dedans.length; i++) dedans[i] = px[i * 4 + 3] > 127 ? 1 : 0;
  const unite = t / RASTER, din = distances(dedans, 0), dout = distances(dedans, 1), sdf = new Float32Array(dedans.length);
  for (let i = 0; i < sdf.length; i++) sdf[i] = (dedans[i] ? sqrt(din[i]) - 0.5 : 0.5 - sqrt(dout[i])) * unite;
  const lire = (x, y) => {
    const fx = min(max((x - a) / unite - 0.5, 0), RASTER - 1.001), fy = min(max((y - a) / unite - 0.5, 0), RASTER - 1.001);
    const i = fx | 0, j = fy | 0, u = fx - i, v = fy - j, k = j * RASTER + i;
    return (sdf[k] * (1 - u) + sdf[k + 1] * u) * (1 - v) + (sdf[k + RASTER] * (1 - u) + sdf[k + RASTER + 1] * u) * v;
  };
  const pas = t / (N - 1), dist = new Float32Array(N * N), h = new Float32Array(N * N);
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) dist[j * N + i] = lire(a + i * pas, a + j * pas);
  let doux = Float32Array.from(dist, (d) => max(d, 0)), tmp = new Float32Array(N * N);
  for (let passe = 0; passe < 10; passe++) {
    for (let j = 1; j < N - 1; j++) for (let i = 1; i < N - 1; i++) {
      const k = j * N + i;
      tmp[k] = (doux[k - N - 1] + doux[k - N] + doux[k - N + 1] + doux[k - 1] + doux[k] + doux[k + 1] + doux[k + N - 1] + doux[k + N] + doux[k + N + 1]) / 9;
    }
    const sw = doux; doux = tmp; tmp = sw;
  }
  let D = 0; for (let k = 0; k < N * N; k++) if (doux[k] > D) D = doux[k];
  for (let k = 0; k < N * N; k++) {
    if (dist[k] <= 0) { h[k] = 0; continue; }
    const m = min(dist[k] / 12, 1), u = min((dist[k] * (1 - m) + doux[k] * m) / D, 1);
    h[k] = 0.52 * D * sqrt(1 - (1 - u) ** 2.4);
  }
  const donnees = new Float32Array(N * N * 18);
  const ecrire = (o, x0, y0, z0, nx, ny, nz, x, y, dk) => {
    donnees[o] = x0; donnees[o + 1] = y0; donnees[o + 2] = z0;
    donnees[o + 3] = nx; donnees[o + 4] = ny; donnees[o + 5] = nz;
    donnees[o + 6] = x; donnees[o + 7] = y; donnees[o + 8] = dk;
  };
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const k = j * N + i, ip = min(i + 1, N - 1), im = max(i - 1, 0), jp = min(j + 1, N - 1) * N, jm = max(j - 1, 0) * N;
    let x = a + i * pas, y = a + j * pas, dk = dist[k];
    if (dk <= 0 && dk > -1.5 * pas) {
      const ex = (dist[j * N + ip] - dist[j * N + im]) / (2 * pas), ey = (dist[jp + i] - dist[jm + i]) / (2 * pas), g2 = ex * ex + ey * ey;
      if (g2 > 0.25) { x -= dk * ex / g2; y -= dk * ey / g2; dk = 0; }
    }
    const gx = (h[j * N + ip] - h[j * N + im]) / (2 * pas), gy = (h[jp + i] - h[jm + i]) / (2 * pas);
    let nx = -gx, ny = gy, nz = 1; const l = Math.hypot(nx, ny, nz); nx /= l; ny /= l; nz /= l;
    const x0 = (x - 50) / 50, y0 = -(y - 52) / 50, z0 = h[k] / 50;
    ecrire(k * 9, x0, y0, z0, nx, ny, nz, x, y, dk);
    ecrire((N * N + k) * 9, x0, y0, -z0, nx, ny, -nz, x, y, dk);
  }
  const indices = [];
  for (let j = 0; j < N - 1; j++) for (let i = 0; i < N - 1; i++) {
    const k = j * N + i;
    if (max(dist[k], dist[k + 1], dist[k + N], dist[k + N + 1]) <= 0) continue;
    const q = N * N + k;
    indices.push(k, k + N, k + 1, k + 1, k + N, k + N + 1, q, q + 1, q + N, q + 1, q + N + 1, q + N);
  }
  if (!gl) return null;
  const vbo = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, vbo); gl.bufferData(gl.ARRAY_BUFFER, donnees, gl.STATIC_DRAW);
  const ibo = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
  return { vbo, ibo, n: indices.length };
}

function distances(masque, cible) {
  const n = RASTER, INF = 1e9, f = new Float64Array(n * n);
  for (let i = 0; i < f.length; i++) f[i] = masque[i] === cible ? 0 : INF;
  const ligne = new Float64Array(n), sortie = new Float64Array(n), v = new Int32Array(n), z = new Float64Array(n + 1);
  const passe = (debut, saut) => {
    for (let i = 0; i < n; i++) ligne[i] = f[debut + i * saut];
    let k = 0; v[0] = 0; z[0] = -INF; z[1] = INF;
    for (let q = 1; q < n; q++) {
      let s;
      do { const p = v[k]; s = ((ligne[q] + q * q) - (ligne[p] + p * p)) / (2 * q - 2 * p); } while (s <= z[k] && --k >= 0);
      k++; v[k] = q; z[k] = s; z[k + 1] = INF;
    }
    k = 0;
    for (let q = 0; q < n; q++) { while (z[k + 1] < q) k++; sortie[q] = (q - v[k]) ** 2 + ligne[v[k]]; }
    for (let i = 0; i < n; i++) f[debut + i * saut] = sortie[i];
  };
  for (let x = 0; x < n; x++) passe(x, n);
  for (let y = 0; y < n; y++) passe(y * n, 1);
  return f;
}

function maillage(forme) {
  const m = maillages.get(forme);
  if (m) return m.vbo ? m : null;
  maillages.set(forme, {});
  calculerMaillage(forme).then((r) => {
    if (!r) return;
    maillages.set(forme, r);
    for (const f of avatars.values()) if (f.forme === forme) f.sale = true;
    relancer();
  }).catch(() => maillages.delete(forme));
  return null;
}

// --- avatars de la page et réactions ---

function allureDe(id) {
  let h = 374761393;
  for (const ch of String(id)) h = Math.imul(h ^ ch.charCodeAt(0), 2654435761);
  const r = (k) => ((h >>> k) & 255) / 255;
  return { lacet: (r(0) - 0.5) * 0.5, roulis: (r(8) - 0.5) * 0.1, cote: r(16) < 0.5 ? -1 : 1 };
}

function chercher() {
  for (const [el, f] of avatars) if (!el.isConnected) { obsVisible.unobserve(el); avatars.delete(el); f.toile.remove(); }
  document.querySelectorAll(".avatar[data-av-forme]").forEach((el) => {
    const f = avatars.get(el);
    if (f) { if (f.classe !== el.className) f.sale = true; return; }
    if (!DESSINS[el.dataset.avForme]) return;
    const c = document.createElement("canvas");
    c.className = "av3d"; c.setAttribute("aria-hidden", "true");
    el.prepend(c);
    const hx = el.dataset.avCouleur || "#cccccc", id = el.dataset.agent || String(random()), base = id.split("~")[0];
    avatars.set(el, {
      toile: c, ctx: c.getContext("2d"), forme: el.dataset.avForme, yeux: YEUX[el.dataset.avYeux] ? el.dataset.avYeux : "ovales",
      couleur: new Float32Array([1, 3, 5].map((i) => parseInt(hx.slice(i, i + 2), 16) / 255)),
      cle: id, allure: allureDe(base), car: caractere(base), phase: idPhase++,
      classe: "", etat: "repos", visible: false, sale: true, pret: false, oeil: null, maj: 0,
    });
    obsVisible.observe(el);
  });
}

let souris = null;
function suivreSouris(e) { if (e.pointerType === "mouse") { souris = { x: e.clientX, y: e.clientY, t: performance.now() }; relancer(); } }
function oublierSouris() { souris = null; }

function versPoint(x, y, garder) {
  const vus = new Map();
  for (const [el, f] of avatars) {
    if (!f.visible || f.etat === "dort" || f.etat === "pause") continue;
    const r = el.getBoundingClientRect(), dx = x - (r.left + r.width / 2), dy = y - (r.top + r.height / 2), d = Math.hypot(dx, dy);
    if (!garder(d, r.width) || (vus.get(f.cle)?.d ?? 1e9) < d) continue;
    const k = r.width * 2.2;
    vus.set(f.cle, { d, h: max(-1, min(1, dx / k)), v: max(-0.8, min(0.8, dy / k)) });
  }
  return vus;
}

export function regarder(cible, auteur) {
  if (!actif || !cible || calme()) return;
  const r = cible.getBoundingClientRect();
  if (!r.width) return;
  for (const [cle, d] of versPoint(r.left + min(r.width / 2, 60), r.top + r.height / 2, () => true)) {
    const V = cerveaux.get(cle);
    if (!V || cle === auteur || cle.split("~")[0] === auteur) continue;
    const debut = V.t + hasard(0.05, 0.45);
    V.attention = { h: d.h, v: d.v, debut, fin: debut + hasard(1.6, 3.2) };
  }
  relancer();
}

export function tournerVers(el, point, duree, delai = 0) {
  const f = avatars.get(el), V = f && cerveaux.get(f.cle);
  if (!actif || !V || calme() || f.etat === "dort" || f.etat === "pause") return;
  const r = el.getBoundingClientRect(), k = r.width * 1.6, b = (x, m) => max(-m, min(m, x));
  V.attention = { h: point ? b((point.x - r.left - r.width / 2) / k, 1) : 0, v: point ? b((point.y - r.top - r.height / 2) / k, 0.8) : 0, debut: V.t + delai, fin: V.t + delai + duree, fort: true };
  relancer();
}

export function faireGeste(agent, nom, cote = 1) {
  const V = cerveaux.get(agent);
  if (!actif || !V || calme() || V.etat === "dort" || V.etat === "pause") return;
  if (nom === "cligne") V.clignements.push(V.t, V.t + 0.28);
  else if (GESTES[nom]?.[1]) V.geste = { nom, debut: V.t, duree: GESTES[nom][0], cote };
}

function toucher(e) {
  const el = e.target.closest && e.target.closest(".avatar[data-agent]"), f = el && avatars.get(el), V = f && cerveaux.get(f.cle);
  if (!V || calme() || f.etat === "dort") return;
  V.geste = { nom: "content", debut: V.t, duree: 0.75, cote: 1 };
  V.eh = 0; V.ev = -0.1; V.corpsA = V.t; V.regard = V.t + hasard(1.5, 3); V.attention = null;
  relancer();
}

function relancer() {
  if (!actif || boucle || pause()) return;
  boucle = requestAnimationFrame(image);
}

// Dans la fenêtre transparente du bureau, chaque demande d'image redessine tout l'écran (jusqu'à 60 fois par seconde) :
// à cadence réduite, on attend avec un minuteur au lieu de demander des images pour rien.
export function cadencer3D(n) { ips = max(4, min(IPS, n)); }

function patienter(ms) {
  if (ips === IPS) { boucle = requestAnimationFrame(image); return; }
  boucle = -1;
  minuteur = setTimeout(() => { boucle = actif ? requestAnimationFrame(image) : 0; }, max(0, ms - 6));
}

function image(maintenant) {
  boucle = 0;
  if (!actif || pause()) return;
  if (aChercher) { aChercher = false; chercher(); }
  const fixe = calme();
  let encore = false;
  const dt = min((maintenant - dernier) / 1000, 0.2);
  if (!fixe && maintenant - dernier < 1000 / ips - 2) { patienter(1000 / ips - (maintenant - dernier)); return; }
  dernier = maintenant; numImage++;
  if (souris && !fixe && maintenant - souris.t < 3000)
    for (const [cle, d] of versPoint(souris.x, souris.y, (dist, w) => dist < max(180, w * 3))) {
      const V = cerveaux.get(cle);
      if (V) V.souris = { h: d.h, v: d.v, image: numImage };
    }
  const mob = estMobile(), dpr = min(window.devicePixelRatio || 1, mob ? 1.75 : 2);
  let x = 0, y = 0, rang = 0;
  const copier = (d) => {
    d.f.ctx.clearRect(0, 0, d.taille, d.taille);
    d.f.ctx.drawImage(toile, d.x, d.y, d.cote, d.cote, 0, 0, d.taille, d.taille);
    if (!d.f.pret) { d.f.pret = true; d.el.classList.add("en-3d"); d.f.classe = d.el.className; }
    d.f.sale = false;
  };
  const vider = () => {
    if (!lot3d.length && !lot4d.length) return;
    const besoin = min(planche, Math.ceil((y + rang) / 256) * 256);
    if (toile.height < besoin) toile.height = besoin;
    const ts = fixe ? 0 : maintenant / 1000;
    if (lot3d.length) {
      gl.useProgram(prog);
      gl.enableVertexAttribArray(loc.aPos); gl.enableVertexAttribArray(loc.aNorm); gl.enableVertexAttribArray(loc.aUv);
      let vbo = null;
      for (const d of lot3d) {
        if (d.m.vbo !== vbo) {
          vbo = d.m.vbo;
          gl.bindBuffer(gl.ARRAY_BUFFER, vbo); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, d.m.ibo);
          gl.vertexAttribPointer(loc.aPos, 3, gl.FLOAT, false, 36, 0);
          gl.vertexAttribPointer(loc.aNorm, 3, gl.FLOAT, false, 36, 12);
          gl.vertexAttribPointer(loc.aUv, 3, gl.FLOAT, false, 36, 24);
        }
        dessiner3D(d, maintenant, dt, fixe);
      }
    }
    if (lot4d.length) {
      gl.useProgram(prog4d);
      gl.disableVertexAttribArray(loc.aNorm); gl.disableVertexAttribArray(loc.aUv);
      gl.bindBuffer(gl.ARRAY_BUFFER, vbo4d);
      gl.enableVertexAttribArray(loc4d.aQ);
      gl.vertexAttribPointer(loc4d.aQ, 2, gl.FLOAT, false, 0, 0);
      for (const d of lot4d) dessiner4D(d, maintenant, ts, dt, fixe);
    }
    for (const d of lot3d) copier(d);
    for (const d of lot4d) copier(d);
    lot3d.length = 0; lot4d.length = 0; x = 0; y = 0; rang = 0;
  };
  for (const [el, f] of avatars) {
    if (!f.visible || !el.isConnected) continue;
    if (f.classe !== el.className) {
      f.classe = el.className; f.sale = true;
      f.etat = (f.classe.match(/\bav-(\S+)/) || [])[1] || "repos";
    }
    if (fixe && !f.sale) continue;
    const est4d = f.forme in FORMES_4D, m = est4d ? true : maillage(f.forme);
    if (!m) { encore = true; continue; }
    if (!fixe) encore = true;
    const cw = el.clientWidth;
    if (!cw) continue;
    if (!fixe && !f.sale && f.pret) {
      const pas = f.etat === "dort" || f.etat === "pause" ? 3 : cw <= 56 && est4d ? 2 : 1;
      if (pas > 1 && numImage % pas !== f.phase % pas) continue;
    }
    const taille = max(16, min(Math.round(cw * MARGE * dpr), mob ? 256 : 360));
    const sur = est4d ? (mob || dpr >= 2 || cw <= 56 ? 1 : 1.25) : (cw <= 56 ? 1 : mob || dpr >= 2 ? 1.25 : 1.75);
    const cote = min(Math.round(taille * sur), est4d ? (mob ? 224 : 288) : (mob ? 384 : 512));
    if (f.toile.width !== taille || f.toile.height !== taille) {
      f.toile.width = f.toile.height = taille;
      f.ctx.imageSmoothingEnabled = true; f.ctx.imageSmoothingQuality = "high";
    }
    if (x + cote > planche) { x = 0; y += rang; rang = 0; }
    if (y + cote > planche) vider();
    (est4d ? lot4d : lot3d).push({ el, f, m, cote, taille, x, y });
    x += cote; rang = max(rang, cote);
  }
  vider();
  if (encore) boucle = requestAnimationFrame(image);
}

// --- vie et états de l'avatar ---

const hasard = (a, b) => a + random() * (b - a);
function bruit(x, graine) {
  const i = floor(x), u = x - i, h = (n) => { const s = sin(n * 127.1 + graine * 311.7) * 43758.5453; return s - floor(s); };
  return (h(i) + (h(i + 1) - h(i)) * u * u * (3 - 2 * u)) * 2 - 1;
}
function caractere(id) {
  let h = 2166136261;
  for (const c of String(id)) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  const r = (k) => ((h >>> k) & 255) / 255;
  return { curiosite: 0.55 + 0.95 * r(0), ampleur: 0.7 + 0.55 * r(8), vivacite: 0.75 + 0.6 * r(16), nervosite: 0.7 + 0.7 * r(24) };
}

const ETATS = {
  repos: { regard: [2.5, 9], h: 1, v: [-0.45, 0.45], face: 0.35, souffle: [3.8, 0.014], gestes: [[18, 50], { saut: 1, ebroue: 1, baille: 1, voisin: 1.4 }] },
  reflechit: { tangage: -0.06, gy: -4.5, taille: 0.92, penche: 0.11, medite: true, regard: [2.2, 5], h: 0.6, v: [-0.95, -0.35], face: 0.08, souffle: [4.2, 0.018], gestes: [[12, 26], { penche: 1, plisse: 1, eureka: 0.9 }] },
  ecrit: { tangage: 0.11, lacet: 0.18, gy: 3.5, ouvert: 0.78, redige: true, regard: [2.5, 5.5], h: 0.3, v: [0.55, 0.95], face: 0.12, souffle: [3.2, 0.014], gestes: [[12, 26], { litligne: 1.3, hoche: 1.1 }] },
  navigue: { tangage: 0.09, gy: 1, ouvert: 0.9, balaye: true, regard: [1.8, 4.2], h: 0.85, v: [-0.25, 0.25], face: 0.12, ample: 1.05, souffle: [3.2, 0.015], gestes: [[12, 26], { clic: 1.4, suit: 1.2, plisse: 0.8 }] },
  attend: { tangage: -0.05, taille: 1.18, elance: true, regard: [1.8, 4.2], h: 0.22, v: [-0.2, 0.05], face: 0.75, souffle: [2.8, 0.018], gestes: [[5.5, 10.5], { sautille: 1, curieux: 1.2, appelle: 1.1 }] },
  en_file: { tangage: -0.03, taille: 1.06, dandine: true, regard: [2, 4.5], h: 0.75, v: [-0.2, 0.25], face: 0.35, souffle: [3, 0.016], gestes: [[12, 26], { trepigne: 1.3, voisin: 1.1, ebroue: 0.5 }] },
  range: { tangage: 0.04, gy: -1, ouvert: 0.72, trie: true, regard: [2.4, 5.2], h: 0.55, v: [-0.45, 0.15], face: 0.15, souffle: [4, 0.016], gestes: [[12, 24], { classe: 1.3, hoche: 1.2 }] },
  pause: { ouvert: 0.35, ferme: true, tourne: 0.3, tangage: 0.05, regard: [14, 32], h: 0.25, v: [0, 0.3], face: 0, calme: 0.4, souffle: [6, 0.008], gestes: null },
  dort: { ouvert: 0.12, ferme: true, tourne: 0.2, couche: 0.16, tangage: 0.14, regard: null, calme: 0.25, souffle: [5, 0.022], gestes: [[25, 70], { retourne: 1 }] },
};

const GESTES = {
  saut: [0.9, (u) => ({ y: u > 0.2 && u < 0.7 ? 0.11 * sin((u - 0.2) / 0.5 * PI) : 0,
    s: u < 0.2 ? -0.07 * sin(u / 0.2 * PI) : u > 0.7 ? -0.06 * sin((u - 0.7) / 0.3 * PI) : 0.035 * sin((u - 0.2) / 0.5 * PI) })],
  ebroue: [0.8, (u) => ({ roulis: 0.13 * sin(u * PI * 7) * (1 - u) ** 1.5, lacet: 0.07 * sin(u * PI * 7 + 1) * (1 - u) ** 1.5,
    s: 0.03 * sin(u * PI), ouvert: -0.6 * sin(min(u * 2, 1) * PI) })],
  baille: [2.4, (u) => { const e = sin(min(u / 0.8, 1) * PI); return { tangage: -0.16 * e, s: 0.06 * e, ouvert: -0.85 * e, gy: -2 * e }; }],
  hoche: [1.2, (u) => ({ tangage: 0.08 * sin(u * PI * 2) * sin(u * PI) })],
  sautille: [1.5, (u) => { const e = sin(u * PI), k = sin(u * PI * 2); return { y: 0.055 * k * k * e, s: 0.028 * (k * k - 0.35) * e }; }],
  penche: [2.6, (u, c) => ({ roulis: 0.14 * c * sin(u * PI), gx: 2 * c * sin(u * PI) })],
  plisse: [1.8, (u) => ({ ouvert: -0.38 * sin(u * PI), tangage: -0.035 * sin(u * PI) })],
  content: [0.75, (u) => ({ y: 0.09 * sin(min(u / 0.6, 1) * PI),
    s: u < 0.12 ? -0.06 * sin(u / 0.12 * PI) : 0.04 * sin(min((u - 0.12) / 0.5, 1) * PI), ouvert: -0.55 * sin(u * PI) })],
  vent: [2.8, (u, c) => { const f = sin(min(u * 1.6, 1) * PI / 2) * (1 - u * u) * (0.85 + 0.15 * sin(u * 40));
    return { roulis: -0.24 * c * f, lacet: 0.12 * c * f, ouvert: -0.6 * f }; }],
  clic: [1.0, (u) => { const e = sin(u * PI) ** 2; return { tangage: 0.09 * e, y: -0.02 * e, s: -0.03 * e, ouvert: -0.25 * e }; }],
  suit: [2.2, (u, c) => { const e = sin(u * PI), v = sin(u * PI * 2) * e; return { lacet: 0.16 * c * v, roulis: -0.04 * c * e, gx: 3.4 * c * v }; }],
  trepigne: [1.35, (u) => { const e = sin(u * PI), k = sin(u * PI * 2); return { y: 0.048 * k * k * e, roulis: 0.055 * k * e, s: 0.025 * (k * k - 0.4) * e }; }],
  classe: [2.2, (u, c) => { const e = sin(u * PI), v = sin(u * PI * 1.5) * e;
    return { lacet: 0.16 * c * v, roulis: 0.05 * c * e, tangage: u > 0.55 ? 0.09 * sin((u - 0.55) / 0.45 * PI) ** 2 : 0, gx: 2.8 * c * v }; }],
  litligne: [2.0, (u) => { const e = sin(u * PI), v = sin(u * PI * 2) * e; return { tangage: 0.06 * e, lacet: 0.08 * v, gx: 3 * v }; }],
  curieux: [2.1, (u, c) => { const e = sin(u * PI) ** 2; return { roulis: 0.14 * c * e, tangage: -0.07 * e, y: 0.02 * e, gx: -1.5 * c * e }; }],
  appelle: [1.4, (u) => { const e = sin(u * PI), b = u < 0.25 ? sin(u / 0.25 * PI) : u > 0.38 && u < 0.63 ? sin((u - 0.38) / 0.25 * PI) : 0;
    return { tangage: -0.06 * e, y: 0.025 * e, s: 0.022 * e, ouvert: -0.82 * b }; }],
  eureka: [1.35, (u) => { const e = sin(u * PI) ** 2; return { tangage: -0.09 * e, y: 0.05 * e, s: 0.04 * e, roulis: -0.06 * e, gy: 2.5 * e }; }],
  voisin: [0, null],
  retourne: [0, null],
};

const ressort = () => ({ x: 0, v: 0 }), VIDE = {};
const poseTampon = { lacet: 0, tangage: 0, roulis: 0, y: 0, sx: 1, sy: 1, ouvert: 1, taille: 1, gx: 0, gy: 0, rot: 0 };

function nouvelleVie(f) {
  const t = hasard(0, 3);
  return { t, etat: "", depuis: 0, maj: 0, cote: f.allure.cote, h: 0, v: 0, eh: 0, ev: 0, corpsA: 0,
    lacet: ressort(), tangage: ressort(), roulis: ressort(), souffle: hasard(0, 6.3), graine: hasard(0, 100),
    regard: t + hasard(0.3, 3), cligne: t + hasard(0.5, 4), clignements: [], geste: null, prochainGeste: t + hasard(4, 20),
    p: { lacet: 0, tangage: 0, roulis: 0, y: 0, sx: 1, sy: 1, ouvert: 1, taille: 1, gx: 0, gy: 0, rot: 0 } };
}

function decider(f, V, E, voisin) {
  const c = f.car, dh = V.eh;
  if (voisin) { V.eh = (random() < 0.5 ? -1 : 1) * hasard(0.85, 1); V.ev = hasard(-0.1, 0.2); V.regard = V.t + hasard(2, 3.5); }
  else if (random() < E.face / sqrt(c.curiosite)) { V.eh = hasard(-0.08, 0.08); V.ev = hasard(-0.08, 0.05); V.regard = V.t + hasard(E.regard[0], E.regard[1]) * 1.2 / c.curiosite; }
  else { V.eh = hasard(-E.h, E.h); V.ev = hasard(E.v[0], E.v[1]); V.regard = V.t + hasard(E.regard[0], E.regard[1]) / c.curiosite; }
  V.corpsA = V.t + hasard(0.07, 0.2) / c.vivacite;
  if (!E.ferme && abs(V.eh - dh) > 0.5 && random() < 0.5) V.clignements.push(V.t + 0.03);
}

function vivre(f, maintenant, dtDefaut) {
  let V = cerveaux.get(f.cle);
  if (!V) cerveaux.set(f.cle, V = nouvelleVie(f));
  if (V.image === numImage && V.etat === f.etat) return V.p;
  const dt = V.maj ? min((maintenant - V.maj) / 1000, 0.25) : dtDefaut;
  V.maj = maintenant;
  const c = f.car, E = ETATS[f.etat] || ETATS.repos;
  V.t += dt;
  const t = V.t;
  if (V.etat !== f.etat) {
    const avant = V.etat;
    V.etat = f.etat; V.depuis = t; V.geste = null;
    if (E.gestes) V.prochainGeste = t + hasard(E.gestes[0][0], E.gestes[0][1]) * 0.5;
    if (E.regard) V.regard = t + (avant ? hasard(0.1, 0.5) : hasard(0.5, 3));
    else { V.eh = 0; V.ev = 0; V.corpsA = t; }
  }
  const reagit = f.etat !== "dort" && f.etat !== "pause";
  const attention = V.attention && t >= V.attention.debut && t < V.attention.fin ? V.attention : null;
  const force = !reagit ? null : attention?.fort ? attention : V.souris && numImage - V.souris.image <= 2 ? V.souris : attention;
  if (force) {
    if (!V.force) { V.corpsA = t + hasard(0.06, 0.15) / c.vivacite; if (!E.ferme && random() < 0.4) V.clignements.push(t + 0.02); }
    V.eh = force.h; V.ev = force.v; V.force = true; V.regard = t + hasard(0.8, 2.5) / c.curiosite;
  } else {
    V.force = false;
    if (E.regard && t >= V.regard) decider(f, V, E, false);
  }
  if (E.gestes && !V.geste && t >= V.prochainGeste) {
    const choix = Object.entries(E.gestes[1]).filter(([g]) => g !== "baille" || t - V.depuis > 90);
    let r = random() * choix.reduce((s, [, p]) => s + p, 0), g = choix[0][0];
    for (const [nom, p] of choix) { r -= p; if (r <= 0) { g = nom; break; } }
    if (g === "voisin") decider(f, V, E, true);
    else if (g === "retourne") V.cote = -V.cote;
    else V.geste = { nom: g, debut: t, duree: GESTES[g][0] / sqrt(c.vivacite), cote: random() < 0.5 ? -1 : 1 };
    V.prochainGeste = t + hasard(E.gestes[0][0], E.gestes[0][1]) / (g === "sautille" ? c.nervosite : c.curiosite);
  }
  if (t >= V.corpsA) { V.h = V.eh; V.v = V.ev; }
  if (!E.ferme && t >= V.cligne) {
    V.clignements.push(t);
    if (random() < 0.15) V.clignements.push(t + 0.26);
    V.cligne = t + hasard(2.5, 8) / c.nervosite;
  }
  let ferme = 1, w0 = 0;
  for (let i = 0; i < V.clignements.length; i++) {
    const d = V.clignements[i], u = t - d;
    if (u >= 0.2) continue;
    V.clignements[w0++] = d;
    if (u >= 0) ferme = min(ferme, u < 0.07 ? 1 - 0.92 * u / 0.07 : 0.08 + 0.92 * (u - 0.07) / 0.13);
  }
  V.clignements.length = w0;
  let g = VIDE;
  if (V.geste) {
    const u = (t - V.geste.debut) / V.geste.duree;
    if (u >= 1) V.geste = null; else g = GESTES[V.geste.nom][1](u, V.geste.cote);
  }
  const ample = 0.5 * c.ampleur * (E.ample || 1) * (force?.fort ? 1.3 : 1), cal = E.calme || 1;
  const cl = (E.lacet || 0) + (E.tourne ? E.tourne * V.cote + f.allure.lacet : 0) + V.h * ample;
  const ct = (E.tangage || 0) + V.v * 0.15;
  const cr = (E.couche ? E.couche * V.cote : 0) + (E.penche ? E.penche * f.allure.cote : 0) + f.allure.roulis - V.h * 0.04;
  const w = 2 * PI * (E.couche ? 0.35 : 0.85 * c.vivacite), w2 = w * w, amort = 2 * 0.72 * w;
  const sl = V.lacet, st = V.tangage, sr = V.roulis;
  for (let pas = dt; pas > 1e-4; pas -= 1 / 60) {
    const h = pas < 1 / 60 ? pas : 1 / 60;
    sl.v += (w2 * (cl - sl.x) - amort * sl.v) * h; sl.x += sl.v * h;
    st.v += (w2 * (ct - st.x) - amort * st.v) * h; st.x += st.v * h;
    sr.v += (w2 * (cr - sr.x) - amort * sr.v) * h; sr.x += sr.v * h;
  }
  const [periode, amp] = E.souffle;
  V.souffle += dt * 2 * PI / periode * (1 + 0.15 * bruit(t * 0.1, V.graine));
  const soupir = 1 + 1.3 * max(0, bruit(t * 0.04, V.graine + 7)) ** 3;
  let dl = 0, dtg = 0, dr = 0, dy = 0, ds = 0, dgx = 0, dgy = 0;
  if (E.balaye) { const b = sin(t * 1.15 + V.graine); dl += 0.08 * b; dr -= 0.025 * b; dgx += 3.2 * b; }
  if (E.dandine) { const b = sin(t * 1.5 + V.graine); dr += 0.055 * b; dy += 0.016 * b * b; }
  if (E.trie) { const b = sin(t * 0.95 + V.graine); dl += 0.12 * b; dr += 0.04 * b; dgx += 2.6 * b; dgy -= 0.8 * b * b; }
  if (E.redige) { const ph = (t * 0.36 + V.graine) % 1, lin = ph < 0.78 ? ph / 0.78 * 2 - 1 : 1 - (ph - 0.78) / 0.22 * 2, pz = ph > 0.68 && ph < 0.82 ? 0.2 : 1, f = sin(t * 3.5 + V.graine);
    dgx += 3.2 * lin; dl += 0.045 * lin; dtg += 0.018 * pz * f; dy += 0.008 * pz * f; }
  if (E.elance) { const b = sin(t * 1.4 + V.graine); dtg -= 0.03 * b; dy += 0.014 * b * b; }
  if (E.medite) { const b = sin(t * 0.75 + V.graine); dr += 0.045 * sin(t * 0.95 + V.graine); dgx += 2.4 * b; dgy -= 1.0 * b * b; }
  const s = amp * soupir * sin(V.souffle) + ds + (g.s || 0), m = cal * c.ampleur, p = V.p;
  p.lacet = sl.x + 0.02 * m * bruit(t * 0.35, V.graine + 1) + dl + (g.lacet || 0);
  p.tangage = st.x + 0.012 * m * bruit(t * 0.4, V.graine + 2) + dtg + (g.tangage || 0);
  p.roulis = sr.x + 0.01 * m * bruit(t * 0.3, V.graine + 3) + dr + (g.roulis || 0);
  p.y = 0.012 * soupir * sin(V.souffle) * (amp / 0.014) + dy + (g.y || 0);
  p.sy = 1 + s; p.sx = 1 - 0.6 * s;
  p.ouvert = max((E.ouvert || 1) + (g.ouvert || 0), 0.05) * ferme;
  p.taille = E.taille || 1;
  p.gx = V.eh * 4.5 + dgx + (g.gx || 0);
  p.gy = (E.gy || 0) + V.ev * 4 + dgy + (g.gy || 0);
  p.rot = f.yeux === "ovales" && (f.etat === "repos" || f.etat === "en_file") ? -14 * PI / 180 : 0;
  const surpris = V.attention && !V.attention.fort ? t - V.attention.debut : -1;
  if (surpris >= 0 && surpris < 0.6) p.taille *= 1 + 0.1 * (1 - surpris / 0.6);
  V.image = numImage;
  return p;
}

function poseFixe(f) {
  const E = ETATS[f.etat] || ETATS.repos, a = f.allure, p = poseTampon;
  p.lacet = (E.lacet || 0) + (E.tourne ? E.tourne * a.cote : 0) + a.lacet * 0.6;
  p.tangage = E.tangage || 0;
  p.roulis = (E.couche ? E.couche * a.cote : 0) + (E.penche ? E.penche * a.cote : 0) + a.roulis;
  p.y = 0; p.sx = 1; p.sy = 1; p.ouvert = E.ouvert || 1; p.taille = E.taille || 1; p.gx = 0; p.gy = E.gy || 0;
  p.rot = f.yeux === "ovales" && (f.etat === "repos" || f.etat === "en_file") ? -14 * PI / 180 : 0;
  return p;
}

// --- dessin (tampons matrices réutilisés, zéro allocation par image) ---

const VIT4D = { dort: .02, pause: .03, range: .09, en_file: .13, reflechit: .15, attend: .15, ecrit: .18, navigue:.18 };
const mA = new Float32Array(16), mB = new Float32Array(16), mT = new Float32Array(16), mS = new Float32Array(16);
const mX = new Float32Array(16), mY = new Float32Array(16), mZ = new Float32Array(16), mR = new Float32Array(16), mMvp = new Float32Array(16);
const N3 = new Float32Array(9), RT = new Float32Array(9);

function mul(a, b, out = a === mA ? mB : mA) {
  for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
    let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k];
    out[i * 4 + j] = s;
  }
  return out;
}
function id16(m) { m.fill(0); m[0] = m[5] = m[10] = m[15] = 1; return m; }
function translation(x, y, z) { const m = id16(mT); m[12] = x; m[13] = y; m[14] = z; return m; }
function echelle(x, y, z) { const m = id16(mS); m[0] = x; m[5] = y; m[10] = z; return m; }
function rotX(a) { const m = id16(mX), c = cos(a), s = sin(a); m[5] = c; m[6] = s; m[9] = -s; m[10] = c; return m; }
function rotY(a) { const m = id16(mY), c = cos(a), s = sin(a); m[0] = c; m[2] = -s; m[8] = s; m[10] = c; return m; }
function rotZ(a) { const m = id16(mZ), c = cos(a), s = sin(a); m[0] = c; m[1] = s; m[4] = -s; m[5] = c; return m; }
function perspective(fov, aspect, pres, loin) {
  const f = 1 / Math.tan(fov / 2), nf = 1 / (pres - loin);
  return new Float32Array([f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (loin + pres) * nf, -1, 0, 0, 2 * loin * pres * nf, 0]);
}

const FOV = 22 * PI / 180, CAM_D = MARGE / Math.tan(FOV / 2);
const PV = mul(perspective(FOV, 1, CAM_D - 2, CAM_D + 2), translation(0, -0.04, -CAM_D), new Float32Array(16));

function uniformesYeux(L, f) {
  const y = YEUX[f.yeux], s = f.oeil.taille, ov = f.ouvert, ry = max(y.ry * s * ov, 0.35);
  gl.uniform3fv(L.uC, f.couleur);
  gl.uniform4f(L.uO1, y.x[0] + f.oeil.gx, y.y + f.oeil.gy, y.rx * s, ry);
  gl.uniform4f(L.uO2, y.x[1] + f.oeil.gx, y.y + f.oeil.gy, y.rx * s, ry);
  gl.uniform1f(L.uR, f.oeil.rot); gl.uniform1f(L.uRf, y.reflet ? 1 : 0); gl.uniform1f(L.uOv, ov);
}

function preparer(f, cote, x, haut, maintenant, dtDefaut, fixe) {
  const p = fixe ? poseFixe(f) : vivre(f, maintenant, dtDefaut);
  const dt = f.maj && !fixe ? min((maintenant - f.maj) / 1000, 0.25) : dtDefaut;
  f.maj = maintenant;
  if (!f.oeil) f.oeil = { taille: p.taille, gx: p.gx, gy: p.gy, rot: p.rot };
  else if (fixe) { f.oeil.taille = p.taille; f.oeil.gx = p.gx; f.oeil.gy = p.gy; f.oeil.rot = p.rot; }
  else {
    const vite = 1 - exp(-dt / 0.13), doux = 1 - exp(-dt / 0.18);
    f.oeil.taille += (p.taille - f.oeil.taille) * doux;
    f.oeil.gx += (p.gx - f.oeil.gx) * vite;
    f.oeil.gy += (p.gy - f.oeil.gy) * vite;
    f.oeil.rot += (p.rot - f.oeil.rot) * doux;
  }
  f.ouvert = fixe || f.ouvert === undefined ? p.ouvert : f.ouvert + (p.ouvert - f.ouvert) * (p.ouvert < f.ouvert - 0.2 ? 1 : 1 - exp(-dt / 0.05));
  const R = mul(mul(rotZ(p.roulis), rotX(p.tangage)), rotY(p.lacet), mR);
  N3[0] = R[0]; N3[1] = R[1]; N3[2] = R[2]; N3[3] = R[4]; N3[4] = R[5]; N3[5] = R[6]; N3[6] = R[8]; N3[7] = R[9]; N3[8] = R[10];
  const bas = toile.height - haut - cote;
  gl.viewport(x, bas, cote, cote); gl.scissor(x, bas, cote, cote);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  return p;
}

function dessiner3D({ f, m, cote, x, y: haut }, maintenant, dt, fixe) {
  const p = preparer(f, cote, x, haut, maintenant, dt, fixe);
  const piv = -0.8, k = ECHELLES[f.forme] || 1;
  let M = translation(0, p.y + piv, 0);
  M = mul(M, mR); M = mul(M, echelle(p.sx, p.sy, p.sx)); M = mul(M, translation(0, -piv, 0));
  if (k !== 1) M = mul(M, echelle(k, k, k));
  gl.uniformMatrix4fv(loc.uMvp, false, mul(PV, M, mMvp)); gl.uniformMatrix3fv(loc.uNorm, false, N3);
  uniformesYeux(loc, f);
  gl.drawElements(gl.TRIANGLES, m.n, gl.UNSIGNED_SHORT, 0);
}

function dessiner4D({ f, cote, x, y: haut }, maintenant, t, dt, fixe) {
  const p = preparer(f, cote, x, haut, maintenant, dt, fixe);
  const k = ECHELLES[f.forme] || 1;
  RT[0] = N3[0]; RT[1] = N3[3]; RT[2] = N3[6]; RT[3] = N3[1]; RT[4] = N3[4]; RT[5] = N3[7]; RT[6] = N3[2]; RT[7] = N3[5]; RT[8] = N3[8];
  const vit = VIT4D[f.etat] || .11, phase = fixe ? .65 + f.allure.lacet * 2.5 : t * vit + f.allure.lacet * 8;
  gl.uniform1i(loc4d.uF, FORMES_4D[f.forme]); gl.uniform1f(loc4d.uT, phase); gl.uniformMatrix3fv(loc4d.uR3, false, RT);
  gl.uniform3f(loc4d.uE, k * p.sx, k * p.sy, k * p.sx); gl.uniform1f(loc4d.uDy, p.y);
  uniformesYeux(loc4d, f);
  gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
}

/* Built from src/water.ts; do not edit. MIT licence. */
var F=Object.defineProperty;var O=(o,t,a)=>t in o?F(o,t,{enumerable:!0,configurable:!0,writable:!0,value:a}):o[t]=a;var h=(o,t,a)=>O(o,typeof t!="symbol"?t+"":t,a);var M=`// Water: one body without a fixed shape, with threads and drops that leave it.
// Used by the bar on the PC (water_gl.py), the phone app and the browser (Water.tsx).
#ifdef GL_ES
precision highp float;
#endif
uniform vec2 u_size;      // picture, in units
uniform float u_down;     // 1 where rows are counted from the bottom (on screen)
uniform float u_unit;     // pixels per unit
uniform float u_time;     // how far the water has flowed
uniform vec4 u_body;      // middle x, y and half width, half height, in units
uniform vec3 u_lit;       // colour of thin water
uniform vec3 u_deep;      // colour of thick water
uniform float u_wild;     // 0 calm .. 1 splashing
uniform float u_dense;    // 0 clear .. 1 dark enough to read words on
uniform float u_ripple[12];  // how far the water has sloshed up, left to right
uniform vec4 u_drop[12];  // x, y, radius
uniform vec3 u_stem[12];  // where its thread of water comes from: x, y, radius (0: torn off)

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 345.45));
  p += dot(p, p + 34.345);
  return fract(p.x * p.y);
}
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
             mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
// Joins two shapes the way water does: with a smooth neck.
float join(float a, float b, float k) {
  float h = max(k - abs(a - b), 0.0) / k;
  return min(a, b) - h * h * k * 0.25;
}
float slosh(float a) {
  float at = clamp(a * 0.5 + 0.5, 0.0, 1.0) * 11.0, sum = 0.0;
  for (int i = 0; i < 12; i++) {
    float w = max(0.0, 1.0 - abs(at - float(i)));
    sum += u_ripple[i] * w * w * (3.0 - 2.0 * w);
  }
  return sum;
}

// 0 a drop, 1 a long stream.
float slim() { return clamp(u_body.z / u_body.w - 1.0, 0.0, 2.0) * 0.5; }

// Where the round end begins that x is in; x itself between the two ends.
float straight(float x) {
  float to = max(0.0, u_body.z - u_body.w);
  return clamp(x, -to, to);
}

// The middle of the stream at x, and how far the water reaches up and down from there
// (y grows downwards, 0 is the middle of the body).
vec3 stream(float x) {
  float W = u_body.z, H = u_body.w, t = u_time;
  float f = x * 0.022, own = 1.0 - 0.55 * u_dense;  // words need steady water
  float mid = -slosh(x / W) * H * (1.6 - 0.7 * u_dense) + H * 0.36 * slim() * own *
              (0.75 * sin(f * 1.7 - t * 1.2) + 0.25 * sin(f * 3.1 - t * 1.7 + 1.3));
  own *= smoothstep(-0.4, 2.2, (W - H - abs(x)) / H);  // the round ends keep their shape
  float up = 1.0 + own * (0.66 * noise(vec2(f * 1.7 - t * 0.7, t * 0.25)) - 0.33);
  float down = 1.0 + own * (0.66 * noise(vec2(f * 1.5 - t * 0.55 + 9.0, t * 0.22)) - 0.33);
  return vec3(mid, H * up, H * down);
}

// The upper and lower edge at x. Both ends are round, as on a capsule, and move as one.
vec2 edges(float x) {
  float from = straight(x), out_ = (x - from) / u_body.w;
  vec3 s = stream(from);
  float tip = sqrt(max(0.0, 1.0 - out_ * out_));
  return vec2(s.x - s.y * tip, s.x + s.z * tip);
}

// How far p is outside the water; negative inside.
float shape(vec2 p) {
  float from = straight(p.x), d;
  if (u_body.z < u_body.w * 1.3) {  // a drop: round, and never quite
    float turn = atan(p.y, p.x), t = u_time;
    float r = 1.0 + 0.045 * sin(2.0 * turn + t * 1.7) + 0.035 * sin(3.0 * turn - t * 2.3) +
              0.02 * sin(5.0 * turn + t * 3.1) - 0.5 * slosh(p.x / u_body.z) * sin(turn);
    d = (length(p / u_body.zw) - r) * u_body.w;
  } else if (from != p.x) {
    vec3 s = stream(from);
    float reach = p.y < s.x ? s.y : s.z;
    d = (length(vec2((p.x - from) / u_body.w, (p.y - s.x) / reach)) - 1.0) * min(reach, u_body.w);
  } else {
    vec2 e = edges(p.x);
    vec2 lean = (edges(p.x + 0.8) - e) / 0.8;
    d = max((e.x - p.y) / sqrt(1.0 + lean.x * lean.x), (p.y - e.y) / sqrt(1.0 + lean.y * lean.y));
  }
  for (int i = 0; i < 12; i++) {
    vec4 b = u_drop[i];
    if (b.z <= 0.0) continue;
    vec2 c = p + u_body.xy - b.xy;
    float r = length(c) - b.z;
    vec3 from = u_stem[i];
    if (from.z > 0.0) {
      vec2 thread = from.xy - b.xy;
      float at = clamp(dot(c, thread) / max(0.01, dot(thread, thread)), 0.0, 1.0);
      r = join(r, length(c - thread * at) - mix(b.z * 0.4, from.z, at * at), 1.4);
      d = join(d, r, 7.0);
    } else {
      d = join(d, r, 2.0);
    }
  }
  return d;
}

// Folds in a sheet of water. They run along the stream and meet where it gets thin.
float folds(float x, float side, float layer, float room) {
  float t = u_time, f = x * 0.02 - t * (0.55 - 0.2 * layer) + layer * 31.0;
  float twist = 2.2 * (noise(vec2(f * 1.1, t * 0.12)) - 0.5);
  float v = side * (1.0 - 0.25 * layer) + twist + 0.22 * sin(x * 0.05 - t * 1.4 + layer * 2.0);
  float broad = noise(vec2(f * 1.5, v * 1.5 + 3.0));
  float silk = noise(vec2(f * 1.8 + 7.0, v * 4.2 + broad * 1.8));
  float fine = noise(vec2(f * 2.6 + 21.0, v * 9.0 + broad * 3.0));
  float calm = 1.0 - 0.6 * u_dense;  // behind words mostly the wide folds stay
  return ((6.5 - 1.5 * u_dense) * broad + 2.6 * calm * silk) * smoothstep(1.0, 9.0, room) +
         0.7 * (1.0 - u_dense) * fine * smoothstep(8.0, 22.0, room);
}

float bulge(float d, float R) {
  float s = 1.0 - clamp(-d / R, 0.0, 1.0);
  return sqrt(1.0 - s * s) * R;
}

vec2 foldSlope(vec2 p, float layer, float e) {
  vec3 m = stream(p.x), n = stream(p.x + e);  // not narrower in the round ends
  vec2 a = vec2(m.x - m.y, m.x + m.z), b = vec2(n.x - n.y, n.x + n.z);
  if (u_body.z < u_body.w * 1.3) a = b = vec2(-1.0, 1.0) * u_body.w;  // a drop
  float room = a.y - a.x, side = (2.0 * p.y - a.x - a.y) / max(4.0, room);
  float here = folds(p.x, side, layer, room);
  float right = folds(p.x + e, (2.0 * p.y - b.x - b.y) / max(4.0, b.y - b.x), layer, room);
  float under = folds(p.x, side + 2.0 * e / max(4.0, room), layer, room);
  return vec2(here - right, here - under) / e;
}

void main() {
  vec2 p = vec2(gl_FragCoord.x, gl_FragCoord.y) / u_unit;
  p.y = mix(p.y, u_size.y - p.y, u_down);
  p -= u_body.xy;
  float d = shape(p);
  float cover = clamp(0.5 - d * u_unit, 0.0, 1.0);
  if (cover <= 0.0) {
    gl_FragColor = vec4(0.0);
    return;
  }
  const float e = 0.6;
  float R = min(u_body.w * 0.9, 15.0);
  float h = bulge(d, R);
  vec2 round_ = vec2(h - bulge(shape(p + vec2(e, 0.0)), R), h - bulge(shape(p + vec2(0.0, e)), R)) / e;
  float inside = smoothstep(0.5, R * 0.6, -d);

  // Light on its way to the eye bends at the back of the water, crosses it, and bends again
  // at the front. 'front' and 'back' are the slopes there, 'turn' is the sum.
  vec2 front = round_ * 0.75 + foldSlope(p, 0.0, e) * inside;
  vec2 across = p - front / (1.0 + length(front)) * h * 0.55;
  vec2 back = round_ * 0.45 + foldSlope(across, 1.0, e) * inside * 0.9;
  vec2 turn = front * 0.52 + back * 0.52;
  turn /= sqrt(1.0 + dot(turn, turn));
  float far = length(turn);

  // What it sees there: straight ahead whatever is behind the water, to the sides the dark
  // room, and in it the lamps: a long one low behind the water, a small one up on the left.
  vec3 col = mix(u_lit, vec3(1.0), 0.55);
  float alpha = 0.16;
  float tint = smoothstep(0.10, 0.42, far), dark = smoothstep(0.38, 0.80, far);
  col = mix(col, u_lit, tint);
  alpha = mix(alpha, 0.55, tint);
  col = mix(col, u_deep, dark);
  alpha = mix(alpha, 0.93, dark);
  col = mix(col, u_deep * 0.3, smoothstep(0.80, 0.97, far) * 0.8);
  float low = smoothstep(0.24, 0.40, turn.y) * (1.0 - smoothstep(0.62, 0.80, turn.y)) *
              (1.0 - smoothstep(0.35, 0.75, abs(turn.x)));
  float high = smoothstep(0.16, 0.06, length((turn - vec2(-0.30, -0.42)) * vec2(1.0, 1.5)));
  float lamp = clamp(low * 0.92 + high, 0.0, 1.0);
  col = mix(col, vec3(0.97, 0.99, 1.0), lamp);
  alpha = mix(alpha, 0.88, lamp);

  // Behind words the water is deep: less light comes through, but it still moves.
  float quiet = u_dense * smoothstep(2.0, 9.0, -d);
  vec3 dim = u_deep * (0.92 + 0.30 * tint - 0.40 * dark) + u_lit * (0.03 + 0.14 * tint + 0.16 * lamp);
  col = mix(col, dim, quiet * 0.9);
  alpha = mix(alpha, 0.92, quiet);

  // The surface itself mirrors the lamps in front.
  vec3 n = normalize(vec3(front, 1.0));
  float glint = pow(max(0.0, dot(n, normalize(vec3(-0.36, -0.58, 0.73)))), 140.0) +
                0.8 * pow(max(0.0, dot(n, normalize(vec3(0.34, -0.36, 0.87)))), 400.0);
  glint = clamp(glint, 0.0, 1.0) * (1.0 - 0.5 * quiet);
  col = mix(col, vec3(1.0), glint);
  alpha = max(alpha, glint) * cover;
  gl_FragColor = vec4(col * alpha, alpha);
}
`;var W="attribute vec2 at; void main() { gl_Position = vec4(at, 0.0, 1.0); }";function L(o){let t=o.createProgram();for(let[r,i]of[[o.VERTEX_SHADER,W],[o.FRAGMENT_SHADER,M]]){let s=o.createShader(r);if(!t||!s)throw new Error("no graphics");o.shaderSource(s,i),o.compileShader(s),o.attachShader(t,s)}if(o.bindAttribLocation(t,0,"at"),o.linkProgram(t),!o.getProgramParameter(t,o.LINK_STATUS))throw new Error(`the water cannot be drawn: ${o.getProgramInfoLog(t)??""}`);o.useProgram(t),o.bindBuffer(o.ARRAY_BUFFER,o.createBuffer()),o.bufferData(o.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),o.STATIC_DRAW),o.enableVertexAttribArray(0),o.vertexAttribPointer(0,2,o.FLOAT,!1,0,0),o.disable(o.BLEND);let e=Object.fromEntries(["size","down","unit","time","body","lit","deep","wild","dense","ripple","drop","stem"].map(r=>[r,o.getUniformLocation(t,`u_${r}`)]));return(r,i,s,n)=>{let{now:d,water:f,drops:p,stems:l}=r;f.spread(p,l),o.viewport(0,0,i,s),o.uniform2f(e.size,i/n,s/n),o.uniform1f(e.down,1),o.uniform1f(e.unit,n),o.uniform1f(e.time,r.flow),o.uniform4f(e.body,...r.body),o.uniform3f(e.lit,...d.lit),o.uniform3f(e.deep,...d.deep),o.uniform1f(e.wild,d.wild),o.uniform1f(e.dense,d.dense),o.uniform1fv(e.ripple,f.heights),o.uniform4fv(e.drop,p),o.uniform3fv(e.stem,l),o.drawArrays(o.TRIANGLES,0,3)}}var c={push:0,jolts:0,side:1};var G=typeof navigator<"u"&&/iPhone|iPad/.test(navigator.userAgent)?-1:1;var x=class{constructor(t=Math.random){h(this,"some",t);h(this,"heights",new Float32Array(12));h(this,"speeds",new Float32Array(12));h(this,"drops",[])}poke(t,a){for(let e=0;e<12;e++){let r=(e-t*11)/1.3;this.speeds[e]-=a*(1-r*r)*Math.exp(-r*r/2)}}add(t){this.drops.length<12&&this.drops.push({...t,age:0})}splash(t,a,e,r=0){let i=2+Math.floor(e*3),s=t[0]+(a*2-1)*t[2]*.8,n=t[1]-t[3]*.45;for(let d=0;d<i;d++){let f=d/(i-1)*2-1;this.add({x:s+f*5,y:n,vx:(f*52+r*90+(this.some()-.5)*20)*e,vy:-185*(.55+.45*this.some())*e,size:1.6+this.some()*2.2,rootX:s+f*7,rootY:n,width:2.2+this.some()*1.6,tear:.28+this.some()*.25})}this.poke(a,e*2.4)}drip(t){let a=t[0]+(this.some()*1.5-.75)*t[2],e=t[1]+t[3]*.7;this.add({x:a,y:e,vx:4*this.some(),vy:4,size:1.5+this.some()*1.6,rootX:a,rootY:e,width:3,tear:.3+this.some()*.12})}step(t,a,e=0,r=0){let i=Math.min(t,.1),{some:s}=this;if(s()<r*i*3&&this.poke(s(),(s()-.5)*2.4*r),s()<(r-.2)*i*2.2&&this.splash(a,.12+.76*s(),.45+.6*r),s()<r*i*1.3&&this.drip(a),Math.abs(e)>12&&s()<i*9){let l=e>0?-1:1;this.splash(a,.5+l*(.1+.35*s()),.85,l)}let n=Math.max(1,Math.ceil(i/.012)),d=i/n,f=this.heights,p=this.speeds;for(let l=0;l<n;l++){let w=0;for(let m=0;m<12;m++){let R=f[Math.max(0,m-1)],z=f[Math.min(11,m+1)],E=e*(.5-m/11),T=150*(R+z-2*f[m])-6*f[m]+E;p[m]=(p[m]+T*d)*(1-1.7*d),w+=f[m]/12}for(let m=0;m<12;m++)f[m]=Math.max(-.5,Math.min(.5,f[m]-w+p[m]*d))}this.drops=this.drops.filter(l=>{l.age+=i,l.vy+=330*i,l.x+=l.vx*i,l.y+=l.vy*i;let w=(l.x-a[0])/a[2],m=a[1]-a[3]*.6;return l.vy>0&&l.age>l.tear&&l.rootY<a[1]&&Math.abs(w)<.9&&l.y>m&&l.y<a[1]?(this.poke(w/2+.5,.25),!1):l.y<a[1]+120})}get calm(){return this.drops.length===0&&this.heights.every(t=>Math.abs(t)<.06)}spread(t,a){t.fill(0),a.fill(0),this.drops.forEach((e,r)=>{t.set([e.x,e.y,e.size],r*4);let i=1-e.age/e.tear;i>0&&a.set([e.rootX,e.rootY,e.width*(.35+.65*i)],r*3)})}};var y=class{constructor(t,a){h(this,"target",t);h(this,"rest",a);h(this,"water",new x);h(this,"drops",new Float32Array(48));h(this,"stems",new Float32Array(36));h(this,"flow",Math.random()*40);h(this,"level",0);h(this,"push",0);h(this,"version",0);h(this,"now");h(this,"heard",0);h(this,"jolts",c.jolts);this.now=t}setLook(t,a){this.target=t,a&&(this.now=t),this.version++}setBody(t){this.rest=t,this.version++}get body(){let[t,a,e,r]=this.rest;return[t,a,e*(1+.06*this.heard),r*(1+.16*this.heard)]}hit(t=.5,a=.9,e=0){this.water.splash(this.body,Math.min(1,Math.max(0,t)),a,e)}touch(t,a){let e=Math.max(-1,Math.min(1,a/24));this.water.poke(Math.min(1,Math.max(0,t)),1.6*Math.abs(e)),Math.abs(e)>.8&&this.water.drops.length<4&&this.hit(t,.7,e)}step(t){let a=Math.min(1,t*5),{now:e,target:r}=this;if(e!==r){let i=(n,d)=>n+(d-n)*a,s=(n,d)=>[i(n[0],d[0]),i(n[1],d[1]),i(n[2],d[2])];this.now={lit:s(e.lit,r.lit),deep:s(e.deep,r.deep),pace:i(e.pace,r.pace),wild:i(e.wild,r.wild),dense:i(e.dense,r.dense)}}this.flow+=this.now.pace*t,this.level>this.heard+.22&&this.water.drops.length<6&&this.hit(.25+.5*Math.random(),.5+.6*this.level),this.heard+=(this.level-this.heard)*Math.min(1,t*(this.level>this.heard?14:5)),this.jolts!==c.jolts&&(this.jolts=c.jolts,this.hit(.5-.35*c.side,1,c.side)),this.water.step(t,this.body,this.push+c.push,this.now.wild),this.push=0}get lively(){return this.level>.05||this.now.wild>.3||!this.water.calm}};var u=(o,t,a)=>[o/255,t/255,a/255],B={blue:{lit:u(143,208,238),deep:u(11,63,115)},green:{lit:u(143,240,192),deep:u(10,90,60)},amber:{lit:u(255,213,138),deep:u(122,67,0)},red:{lit:u(255,138,146),deep:u(176,12,34)}},A=({colour:o,pace:t=.7,wild:a=.1,dense:e=.9})=>({...B[o],pace:t,wild:a,dense:e}),v=matchMedia("(prefers-reduced-motion: reduce)"),b=new Set,g=null,_=!1,k=class{constructor(t,a,e=18){h(this,"box",t);h(this,"spill",e);h(this,"stage");h(this,"canvas",document.createElement("canvas"));h(this,"width",0);h(this,"height",0);h(this,"last",0);h(this,"drawn",-1);this.stage=new y(A(a),[0,0,1,1]),this.canvas.setAttribute("aria-hidden","true"),this.canvas.style.cssText=`position:absolute;pointer-events:none;z-index:0;left:${-e}px;top:${-e}px`,t.prepend(this.canvas),new ResizeObserver(()=>this.fit()).observe(t),this.fit(),b.add(this),_&&t.classList.add("no-water")}fit(){let{offsetWidth:t,offsetHeight:a}=this.box;!t||!a||(this.width=t+2*this.spill,this.height=a+2.5*this.spill,this.canvas.style.width=`${this.width}px`,this.canvas.style.height=`${this.height}px`,this.stage.setBody([this.width/2,this.spill+a/2,t/2*.98,a/2*.9]))}look(t){this.stage.setLook(A(t),v.matches)}hit(t,a){v.matches||this.stage.hit(t,a)}set level(t){this.stage.level=v.matches?0:t}};function P(o){if(requestAnimationFrame(P),_||!b.size)return;if(!g)try{let e=document.createElement("canvas"),r=e.getContext("webgl",{antialias:!1,powerPreference:"low-power"});if(!r)throw new Error("no graphics");e.addEventListener("webglcontextlost",()=>g=null),g={canvas:e,paint:L(r)}}catch{_=!0;for(let e of b)e.box.classList.add("no-water");return}let{canvas:t,paint:a}=g;for(let e of b){if(!e.width||(v.matches?e.drawn===e.stage.version:o-e.last<(e.stage.lively?15:30)))continue;let r=e.canvas.getBoundingClientRect();if(!r.width||r.bottom<0||r.top>innerHeight)continue;v.matches||e.stage.step(Math.min(.1,(o-e.last)/1e3)),e.last=o,e.drawn=e.stage.version;let i=Math.min(2,Math.max(1.5,devicePixelRatio)),s=Math.round(e.width*i),n=Math.round(e.height*i);(t.width<s||t.height<n)&&(t.width=Math.max(t.width,s),t.height=Math.max(t.height,n)),a(e.stage,s,n,i),(e.canvas.width!==s||e.canvas.height!==n)&&(e.canvas.width=s,e.canvas.height=n);let d=e.canvas.getContext("2d");d?.clearRect(0,0,s,n),d?.drawImage(t,0,t.height-n,s,n,0,0,s,n)}}requestAnimationFrame(P);addEventListener("pointermove",o=>{if(!v.matches)for(let t of b){let a=t.canvas.getBoundingClientRect(),[e,r,i,s]=t.stage.body,n=(o.clientX-a.left-e)/i;Math.abs(n)<=1&&Math.abs(o.clientY-a.top-r)<=s*1.2&&t.stage.touch(n/2+.5,o.movementX)}},{passive:!0});var tt=(o,t,a)=>new k(o,t,a);export{tt as water};

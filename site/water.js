/* Built from src/water.ts; do not edit. MIT licence. */
var A=Object.defineProperty;var E=(e,t,i)=>t in e?A(e,t,{enumerable:!0,configurable:!0,writable:!0,value:i}):e[t]=i;var s=(e,t,i)=>E(e,typeof t!="symbol"?t+"":t,i);var f=class{constructor(t,i,o,n){s(this,"target",t);s(this,"x",i);s(this,"y",o);s(this,"radius",n);s(this,"flow",Math.random()*40);s(this,"clock",5);s(this,"level",0);s(this,"voice",0);s(this,"version",0);s(this,"now");s(this,"stir",[0,0,0]);this.now=t}setLook(t,i){this.target=t,i&&(this.now=t),this.version++}place(t,i,o){[this.x,this.y,this.radius]=[t,i,o],this.version++}touch(t=.8,i=0,o=0){this.stir[0]=i,this.stir[1]=o,this.stir[2]=Math.min(1,Math.max(this.stir[2],t))}brush(t,i){this.touch(Math.min(.9,this.stir[2]+.15),t,i)}step(t){let{now:i,target:o}=this;if(i!==o){let l=Math.min(1,t*5),a=(c,h)=>c+(h-c)*l,r=(c,h)=>[a(c[0],h[0]),a(c[1],h[1]),a(c[2],h[2])];this.now={lit:r(i.lit,o.lit),deep:r(i.deep,o.deep),pace:a(i.pace,o.pace),busy:a(i.busy,o.busy),dense:a(i.dense,o.dense)}}this.flow+=this.now.pace*t,this.clock+=t,this.stir[2]*=Math.exp(-1.8*t);let n=this.level;this.voice+=(n-this.voice)*Math.min(1,t*(n>this.voice?14:5))}get lively(){return this.voice>.04||this.stir[2]>.04||this.now.busy>.3}};var _=`// A ball of water. The PC (island_art.py), the phone app and the browser (Water.tsx) and the
// website draw the same one. After a change run scripts/sync_water.py.
//
// It is a real body: waves run round it in three dimensions and push its edge in and out, thin
// water lets the background through, and its far side shines through its near side. It has no
// mirror, no lens and no bright rim, so that it never looks like glass.
#ifdef GL_ES
precision highp float;
#endif
uniform vec2 u_size;      // picture, in units
uniform float u_down;     // 1 where rows are counted from the bottom (on screen)
uniform float u_unit;     // pixels per unit
uniform vec2 u_middle;    // of the ball, in units
uniform float u_radius;
uniform float u_clock;    // seconds
uniform float u_time;     // how far the water has flowed, from right to left
uniform float u_voice;    // 0 .. 1: somebody speaks and it vibrates
uniform float u_busy;     // 0 .. 1: JARVIS works and the waves are higher
uniform float u_dense;    // 0 .. 1: dark enough in the middle for a sign
uniform float u_asks;     // 0 .. 1: amber light from the edge
uniform vec3 u_touch;     // where the mouse stirs it (ball units) and how much, 0 .. 1
uniform vec2 u_pull;      // it moves this way and leaves a tail, 0 .. 1 long
uniform vec3 u_lit, u_deep;  // colours of thin and thick water

mat2 turn(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

// Height of the water at a point in space: long waves, and ripples that ride on them.
float wave(vec3 p) {
  float t = u_clock;
  vec3 k = p * vec3(3.3, 5.7, 3.3);
  k += 0.60 * sin(k.yzx * 0.9 + vec3(0.0, 1.7, 3.1) + t * vec3(0.60, 0.43, 0.66));
  k += 0.42 * sin(k.zxy * 1.7 + vec3(2.3, 0.4, 4.4) - t * vec3(0.75, 0.55, 0.85));
  float a = sin(k.y + 0.8 * sin(k.x)), b = sin(k.x * 1.2 - k.z), c = sin(k.z * 1.1 + k.y * 0.7);
  float h = 0.55 * a + 0.30 * b * c;
  k += 0.35 * sin(k.yzx * 2.3 - t * vec3(1.1, 0.9, 1.2)) + 0.8 * h;
  return h + 0.28 * sin(k.y * 2.7 + 1.2 * sin(k.x * 1.9)) * (0.6 + 0.4 * b);
}
// The same on the ball: the current carries the waves round it, the mouse makes rings.
float sea(vec3 p) {
  float r = length(p.xy - u_touch.xy);
  float rings = u_touch.z * sin(r * 13.0 - u_clock * 12.0) * exp(-1.6 * r) * smoothstep(-0.2, 0.3, p.z);
  p.xz = turn(u_time * 0.5) * p.xz;
  p.xy = turn(0.35) * p.xy;
  return wave(p) + 0.9 * rings;
}
// Its outline, 1 on average: never still and never quite round.
float outline(vec2 d) {
  float t = u_clock, s = u_time * 0.5, a = atan(d.y, d.x);
  float slow = 0.45 * sin(d.x * 2.6 + d.y * 1.3 + s + t * 0.9) + 0.35 * sin(d.y * 3.7 - d.x * 1.9 - t * 1.15) + 0.20 * sin(d.x * 6.1 + d.y * 4.3 + t * 1.7 + s);
  float hum = sin(6.0 * a + 0.4) * sin(t * 31.0) + 0.8 * sin(9.0 * a + 1.3) * sin(t * 39.0);
  float near = length(u_touch.xy) > 0.05 ? max(dot(d, normalize(u_touch.xy)), 0.0) : 0.0;
  float far = length(u_pull), tail = far > 0.001 ? far * pow(max(dot(d, -u_pull / far), 0.0), 5.0) : 0.0, nose = max(dot(d, u_pull), 0.0);
  return 0.95 + (0.060 + 0.035 * u_busy) * (slow + 0.45 * sea(vec3(d, 0.0))) + 0.026 * u_voice * hum
    + u_touch.z * 0.09 * near * near * near * (0.6 + 0.4 * sin(t * 9.0)) + 0.50 * tail - 0.06 * nose;
}
// Colour and opacity. n: the way the surface looks, h: its height, back: the far side's
// height, z: how thick the water is here (0 .. 1), out: the way the whole body looks.
vec4 look(vec3 n, vec3 out_, float h, float back, float z) {
  vec3 sun = normalize(vec3(-0.5, -0.8, 0.5));
  float day = dot(n, sun), full = 1.0 - exp(-1.5 * z * (1.0 + 0.35 * h));
  vec3 col = mix(mix(u_deep, u_lit, 0.78), u_deep * 0.92, full * (0.92 - 0.35 * smoothstep(-0.4, 0.7, h)));
  // Daylight that went through the water comes out below, soft
  float through = smoothstep(0.1, 1.0, -dot(out_, sun)) * (0.5 + 0.5 * z);
  col = mix(col, mix(u_deep, u_lit, 0.85), 0.55 * through + 0.22 * smoothstep(0.0, 0.7, back) * z);
  col *= 0.70 + 0.55 * max(day, -0.45);
  float crest = smoothstep(0.15, 0.85, h + 0.25 * day);
  col = mix(col, u_lit * 1.06, crest * 0.65);
  float gleam = pow(max(dot(n, normalize(sun + vec3(0, 0, 1))), 0.0), 18.0) * smoothstep(-0.1, 0.6, h);
  col += mix(u_lit, vec3(1.0), 0.45) * gleam * 0.34;
  return vec4(col, min(1.0, mix(0.34, 0.88, full) + 0.22 * crest + 0.14 * gleam));
}
// The ball at q (its radius is 1). grain: pixels in its radius.
vec4 ball(vec2 q, float grain) {
  float far = length(q);
  vec2 d = q / max(far, 0.001);
  float edge = outline(d), deep = edge - far, e = 0.04;
  float l = min(far / edge, 1.0), z = sqrt(1.0 - l * l);
  vec3 p = vec3(d * l, z);
  float h = sea(p);
  vec3 up = vec3(sea(p + vec3(e, 0, 0)) - h, sea(p + vec3(0, e, 0)) - h, sea(p + vec3(0, 0, e)) - h) / e;
  vec3 n = normalize(p - 0.16 * (up - p * dot(up, p)));
  vec4 col = look(n, p, h, sea(vec3(p.xy, -z)), z);
  col.rgb = mix(col.rgb, u_deep * 0.5, u_dense * (1.0 - smoothstep(0.35, 0.85, l)));
  col.a = mix(col.a, 0.96, u_dense * (1.0 - smoothstep(0.45, 0.95, l)));
  // Amber water at the edge, with the same waves in it
  float amber = u_asks * smoothstep(0.30, 0.90, l), light = 0.38 + 0.75 * dot(col.rgb, vec3(0.3, 0.4, 0.3));
  col = mix(col, vec4(vec3(1.0, 0.68, 0.20) * light, max(col.a, 0.85)), amber);
  col.a *= smoothstep(0.0, 1.0, deep * grain / 2.2 + 0.2);
  // Drops that leave it while it is stirred, and fall back
  float wild = clamp(max(u_touch.z, length(u_pull)) + 0.6 * u_busy, 0.0, 1.0);
  if (wild > 0.02 && far > 0.8) for (int i = 0; i < 4; i++) {
    float f = float(i), a = 1.9 * f + 0.7 * sin(u_clock * 0.9 + f) - u_clock * 0.35;
    float life = sin(u_clock * (1.7 + 0.3 * f) + 2.4 * f);
    vec2 c = q - (0.98 + 0.09 * life) * vec2(cos(a), sin(a));
    float r = (0.035 + 0.015 * sin(5.0 * f)) * wild, in_ = 1.0 - length(c) / r;
    float shows = smoothstep(0.0, 1.0, in_ * r * grain / 1.5 + 0.3) * 0.85;
    vec3 drop = mix(u_deep, u_lit, 0.55 - 0.45 * c.y / r);
    col = mix(col, vec4(drop, max(col.a, shows)), shows * step(deep, 0.0));
  }
  return col;
}
void main() {
  vec2 p = gl_FragCoord.xy / u_unit;
  p.y = mix(p.y, u_size.y - p.y, u_down);
  vec4 col = ball((p - u_middle) / u_radius, u_radius * u_unit);
  gl_FragColor = vec4(min(col.rgb, 1.0) * col.a, col.a);
}
`;var M="attribute vec2 at; void main() { gl_Position = vec4(at, 0.0, 1.0); }";function k(e){let t=e.createProgram();for(let[n,l]of[[e.VERTEX_SHADER,M],[e.FRAGMENT_SHADER,_]]){let a=e.createShader(n);if(!t||!a)throw new Error("no graphics");e.shaderSource(a,l),e.compileShader(a),e.attachShader(t,a)}if(e.bindAttribLocation(t,0,"at"),e.linkProgram(t),!e.getProgramParameter(t,e.LINK_STATUS))throw new Error(`the water cannot be drawn: ${e.getProgramInfoLog(t)??""}`);e.useProgram(t),e.bindBuffer(e.ARRAY_BUFFER,e.createBuffer()),e.bufferData(e.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),e.STATIC_DRAW),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,2,e.FLOAT,!1,0,0),e.disable(e.BLEND);let o=Object.fromEntries(["size","down","unit","middle","radius","clock","time","voice","busy","dense","asks","touch","pull","lit","deep"].map(n=>[n,e.getUniformLocation(t,`u_${n}`)]));return({now:n,x:l,y:a,radius:r,clock:c,flow:h,voice:R,stir:z},x,y,b)=>{e.viewport(0,0,x,y),e.uniform2f(o.size,x/b,y/b),e.uniform1f(o.down,1),e.uniform1f(o.unit,b),e.uniform2f(o.middle,l,a),e.uniform1f(o.radius,r),e.uniform1f(o.clock,c),e.uniform1f(o.time,h),e.uniform1f(o.voice,R),e.uniform1f(o.busy,n.busy),e.uniform1f(o.dense,n.dense),e.uniform1f(o.asks,0),e.uniform3f(o.touch,...z),e.uniform2f(o.pull,0,0),e.uniform3f(o.lit,...n.lit),e.uniform3f(o.deep,...n.deep),e.drawArrays(e.TRIANGLES,0,3)}}var u=(e,t,i)=>[e/255,t/255,i/255],S={blue:{lit:u(143,208,238),deep:u(11,63,115)},green:{lit:u(143,240,192),deep:u(10,90,60)},amber:{lit:u(255,213,138),deep:u(122,67,0)},red:{lit:u(255,138,146),deep:u(176,12,34)}},g=({colour:e,pace:t=.7,busy:i=0,dense:o=0})=>({...S[e],pace:t,busy:i,dense:o}),m=matchMedia("(prefers-reduced-motion: reduce)"),d=new Set,p=null,v=!1,w=class{constructor(t,i,o=14){s(this,"box",t);s(this,"spill",o);s(this,"ball");s(this,"canvas",document.createElement("canvas"));s(this,"width",0);s(this,"height",0);s(this,"last",0);s(this,"drawn",-1);this.ball=new f(g(i),0,0,1),this.canvas.setAttribute("aria-hidden","true"),this.canvas.style.cssText=`position:absolute;pointer-events:none;z-index:0;left:${-o}px;top:${-o}px`,t.prepend(this.canvas),new ResizeObserver(()=>this.fit()).observe(t),this.fit(),d.add(this),v&&t.classList.add("no-water")}fit(){let{offsetWidth:t,offsetHeight:i}=this.box;!t||!i||(this.width=t+2*this.spill,this.height=i+2*this.spill,this.canvas.style.width=`${this.width}px`,this.canvas.style.height=`${this.height}px`,this.ball.place(this.width/2,this.height/2,Math.min(t,i)/2))}look(t){this.ball.setLook(g(t),m.matches)}touch(){m.matches||this.ball.touch()}set level(t){this.ball.level=m.matches?0:t}};function L(e){if(requestAnimationFrame(L),v||!d.size)return;if(!p)try{let o=document.createElement("canvas"),n=o.getContext("webgl",{antialias:!1,powerPreference:"low-power"});if(!n)throw new Error("no graphics");o.addEventListener("webglcontextlost",()=>p=null),p={canvas:o,paint:k(n)}}catch{v=!0;for(let o of d)o.box.classList.add("no-water");return}let{canvas:t,paint:i}=p;for(let o of d){if(!o.width||(m.matches?o.drawn===o.ball.version:e-o.last<(o.ball.lively?15:30)))continue;let n=o.canvas.getBoundingClientRect();if(!n.width||n.bottom<0||n.top>innerHeight)continue;m.matches||o.ball.step(Math.min(.1,(e-o.last)/1e3)),o.last=e,o.drawn=o.ball.version;let l=Math.min(2,Math.max(1.5,devicePixelRatio)),a=Math.round(o.width*l),r=Math.round(o.height*l);(t.width<a||t.height<r)&&(t.width=Math.max(t.width,a),t.height=Math.max(t.height,r)),i(o.ball,a,r,l),(o.canvas.width!==a||o.canvas.height!==r)&&(o.canvas.width=a,o.canvas.height=r);let c=o.canvas.getContext("2d");c?.clearRect(0,0,a,r),c?.drawImage(t,0,t.height-r,a,r,0,0,a,r)}}requestAnimationFrame(L);addEventListener("pointermove",e=>{if(!m.matches)for(let t of d){let i=t.canvas.getBoundingClientRect(),{x:o,y:n,radius:l}=t.ball,[a,r]=[(e.clientX-i.left-o)/l,(e.clientY-i.top-n)/l];Math.hypot(a,r)<1&&t.ball.brush(a,r)}},{passive:!0});var D=(e,t,i)=>new w(e,t,i);export{D as water};

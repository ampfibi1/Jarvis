/* Built from src/water.ts; do not edit. MIT licence. */
var A=Object.defineProperty;var E=(e,t,i)=>t in e?A(e,t,{enumerable:!0,configurable:!0,writable:!0,value:i}):e[t]=i;var s=(e,t,i)=>E(e,typeof t!="symbol"?t+"":t,i);var d=class{constructor(t,i,o,n){s(this,"target",t);s(this,"x",i);s(this,"y",o);s(this,"radius",n);s(this,"flow",Math.random()*40);s(this,"clock",5);s(this,"level",0);s(this,"voice",0);s(this,"version",0);s(this,"now");s(this,"touched",0);this.now=t}setLook(t,i){this.target=t,i&&(this.now=t),this.version++}place(t,i,o){[this.x,this.y,this.radius]=[t,i,o],this.version++}touch(t=.8){this.touched=Math.min(1,Math.max(this.touched,t))}step(t){let{now:i,target:o}=this;if(i!==o){let c=Math.min(1,t*5),a=(h,u)=>h+(u-h)*c,r=(h,u)=>[a(h[0],u[0]),a(h[1],u[1]),a(h[2],u[2])];this.now={lit:r(i.lit,o.lit),deep:r(i.deep,o.deep),pace:a(i.pace,o.pace),busy:a(i.busy,o.busy),dense:a(i.dense,o.dense)}}this.flow+=this.now.pace*t,this.clock+=t,this.touched*=Math.exp(-3*t);let n=Math.max(this.level,this.touched);this.voice+=(n-this.voice)*Math.min(1,t*(n>this.voice?14:5))}get lively(){return this.voice>.04||this.now.busy>.3}};var _=`// A ball of water. The PC (island_art.py), the phone app and the browser (Water.tsx) and the
// website draw the same one. After a change run scripts/sync_water.py.
#ifdef GL_ES
precision highp float;
#endif
uniform vec2 u_size;      // picture, in units
uniform float u_down;     // 1 where rows are counted from the bottom (on screen)
uniform float u_unit;     // pixels per unit
uniform vec2 u_middle;    // of the ball, in units
uniform float u_radius;
uniform float u_clock;    // seconds
uniform float u_time;     // how far the water inside has flowed, from right to left
uniform float u_voice;    // 0 .. 1: somebody speaks (or touches it) and it vibrates
uniform float u_busy;     // 0 .. 1: JARVIS works and slow waves run around it
uniform float u_dense;    // 0 .. 1: dark enough in the middle for a sign
uniform float u_asks;     // 0 .. 1: amber light from the edge
uniform vec3 u_lit, u_deep;  // colours of thin and thick water

float hash(vec2 p) { p = fract(p * vec2(123.34, 345.45)); p += dot(p, p + 34.345); return fract(p.x * p.y); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
// How far the surface is from the middle: never quite round. A voice makes small waves on it.
float surface(vec2 b) {
  float a = atan(b.y, b.x), t = u_clock;
  float hum = sin(6.0 * a + 0.4) * sin(t * 31.0) + 0.8 * sin(9.0 * a + 1.3) * sin(t * 39.0);
  float slow = sin(2.0 * a + t * 2.1) + 0.7 * sin(3.0 * a - t * 3.3);
  return 1.0 + (0.012 + 0.022 * u_busy) * slow + 0.026 * u_voice * hum;
}
void main() {
  vec2 p = gl_FragCoord.xy / u_unit;
  p.y = mix(p.y, u_size.y - p.y, u_down);
  p -= u_middle;
  float edge = u_radius * surface(p), far = length(p);
  vec2 q = p / edge;
  float l = min(1.0, length(q)), t = u_clock, s = u_time, z = sqrt(max(0.0, 1.0 - l * l));
  // What is seen through it trembles with the vibration.
  q += 0.030 * u_voice * z * vec2(sin(q.y * 11.0 + t * 31.0), sin(q.x * 11.0 - t * 27.0));
  vec2 n = q / max(l, 0.001);
  // Swirls inside, bent by the round surface
  vec2 in_ = q * (1.0 + 0.9 * (1.0 - z)) * 1.5;
  float swirl = noise(in_ * 1.3 + vec2(s * 0.55, noise(in_ * 1.7 + s * 0.4) * 2.2));
  float silk = noise(vec2(in_.x * 1.6 + s * 0.8, in_.y * 5.0 + swirl * 5.0));
  vec3 col = mix(u_deep * 0.80, mix(u_deep, u_lit, 0.55), smoothstep(-0.75, 0.95, q.y + 0.25 * q.x));
  col += u_lit * (smoothstep(0.52, 0.86, silk) * 0.34 + smoothstep(0.55, 0.9, swirl) * 0.16) * (0.35 + 0.65 * z);
  col = mix(col, u_deep * 0.30, smoothstep(0.62, 0.97, l) * (0.80 - 0.55 * smoothstep(-0.1, 0.9, n.y)));
  float low = smoothstep(0.58, 0.82, l) * (1.0 - smoothstep(0.90, 0.985, l)) * smoothstep(0.35, 1.0, dot(n, normalize(vec2(0.35, 1.0))));
  col = mix(col, mix(u_lit, vec3(1.0), 0.75), low * 0.85);
  col = mix(col, mix(u_lit, vec3(1.0), 0.35), smoothstep(0.90, 0.985, l) * (0.30 + 0.45 * smoothstep(0.2, 1.0, dot(n, normalize(vec2(-0.5, -1.0))))));
  // Two windows mirrored on the surface
  col += smoothstep(0.24, 0.08, length((q - vec2(-0.36, -0.52)) * vec2(1.0, 1.7) + 0.05 * sin(t * 2.0 + q.yx * 6.0))) * 0.85;
  col += smoothstep(0.075, 0.02, length(q - vec2(-0.62, -0.18))) * 0.7;
  // Dark and steady behind a sign, so that it can be read
  col = mix(col, u_deep * 0.62, u_dense * smoothstep(0.85, 0.35, l));
  col = mix(col, vec3(1.0, 0.72, 0.25), u_asks * 0.85 * smoothstep(0.66, 0.98, l));
  float alpha = mix(0.90, 0.98, l) * clamp((edge - far) * u_unit + 0.5, 0.0, 1.0);
  gl_FragColor = vec4(min(col, 1.0) * alpha, alpha);
}
`;var M="attribute vec2 at; void main() { gl_Position = vec4(at, 0.0, 1.0); }";function k(e){let t=e.createProgram();for(let[n,c]of[[e.VERTEX_SHADER,M],[e.FRAGMENT_SHADER,_]]){let a=e.createShader(n);if(!t||!a)throw new Error("no graphics");e.shaderSource(a,c),e.compileShader(a),e.attachShader(t,a)}if(e.bindAttribLocation(t,0,"at"),e.linkProgram(t),!e.getProgramParameter(t,e.LINK_STATUS))throw new Error(`the water cannot be drawn: ${e.getProgramInfoLog(t)??""}`);e.useProgram(t),e.bindBuffer(e.ARRAY_BUFFER,e.createBuffer()),e.bufferData(e.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),e.STATIC_DRAW),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,2,e.FLOAT,!1,0,0),e.disable(e.BLEND);let o=Object.fromEntries(["size","down","unit","middle","radius","clock","time","voice","busy","dense","asks","lit","deep"].map(n=>[n,e.getUniformLocation(t,`u_${n}`)]));return({now:n,x:c,y:a,radius:r,clock:h,flow:u,voice:g},x,y,b)=>{e.viewport(0,0,x,y),e.uniform2f(o.size,x/b,y/b),e.uniform1f(o.down,1),e.uniform1f(o.unit,b),e.uniform2f(o.middle,c,a),e.uniform1f(o.radius,r),e.uniform1f(o.clock,h),e.uniform1f(o.time,u),e.uniform1f(o.voice,g),e.uniform1f(o.busy,n.busy),e.uniform1f(o.dense,n.dense),e.uniform1f(o.asks,0),e.uniform3f(o.lit,...n.lit),e.uniform3f(o.deep,...n.deep),e.drawArrays(e.TRIANGLES,0,3)}}var l=(e,t,i)=>[e/255,t/255,i/255],S={blue:{lit:l(143,208,238),deep:l(11,63,115)},green:{lit:l(143,240,192),deep:l(10,90,60)},amber:{lit:l(255,213,138),deep:l(122,67,0)},red:{lit:l(255,138,146),deep:l(176,12,34)}},L=({colour:e,pace:t=.7,busy:i=0,dense:o=0})=>({...S[e],pace:t,busy:i,dense:o}),m=matchMedia("(prefers-reduced-motion: reduce)"),f=new Set,p=null,v=!1,w=class{constructor(t,i,o=8){s(this,"box",t);s(this,"spill",o);s(this,"ball");s(this,"canvas",document.createElement("canvas"));s(this,"width",0);s(this,"height",0);s(this,"last",0);s(this,"drawn",-1);this.ball=new d(L(i),0,0,1),this.canvas.setAttribute("aria-hidden","true"),this.canvas.style.cssText=`position:absolute;pointer-events:none;z-index:0;left:${-o}px;top:${-o}px`,t.prepend(this.canvas),new ResizeObserver(()=>this.fit()).observe(t),this.fit(),f.add(this),v&&t.classList.add("no-water")}fit(){let{offsetWidth:t,offsetHeight:i}=this.box;!t||!i||(this.width=t+2*this.spill,this.height=i+2*this.spill,this.canvas.style.width=`${this.width}px`,this.canvas.style.height=`${this.height}px`,this.ball.place(this.width/2,this.height/2,Math.min(t,i)/2))}look(t){this.ball.setLook(L(t),m.matches)}touch(){m.matches||this.ball.touch()}set level(t){this.ball.level=m.matches?0:t}};function R(e){if(requestAnimationFrame(R),v||!f.size)return;if(!p)try{let o=document.createElement("canvas"),n=o.getContext("webgl",{antialias:!1,powerPreference:"low-power"});if(!n)throw new Error("no graphics");o.addEventListener("webglcontextlost",()=>p=null),p={canvas:o,paint:k(n)}}catch{v=!0;for(let o of f)o.box.classList.add("no-water");return}let{canvas:t,paint:i}=p;for(let o of f){if(!o.width||(m.matches?o.drawn===o.ball.version:e-o.last<(o.ball.lively?15:30)))continue;let n=o.canvas.getBoundingClientRect();if(!n.width||n.bottom<0||n.top>innerHeight)continue;m.matches||o.ball.step(Math.min(.1,(e-o.last)/1e3)),o.last=e,o.drawn=o.ball.version;let c=Math.min(2,Math.max(1.5,devicePixelRatio)),a=Math.round(o.width*c),r=Math.round(o.height*c);(t.width<a||t.height<r)&&(t.width=Math.max(t.width,a),t.height=Math.max(t.height,r)),i(o.ball,a,r,c),(o.canvas.width!==a||o.canvas.height!==r)&&(o.canvas.width=a,o.canvas.height=r);let h=o.canvas.getContext("2d");h?.clearRect(0,0,a,r),h?.drawImage(t,0,t.height-r,a,r,0,0,a,r)}}requestAnimationFrame(R);addEventListener("pointermove",e=>{if(!m.matches)for(let t of f){let i=t.canvas.getBoundingClientRect(),{x:o,y:n,radius:c}=t.ball;Math.hypot(e.clientX-i.left-o,e.clientY-i.top-n)<c&&t.ball.touch(.3)}},{passive:!0});var H=(e,t,i)=>new w(e,t,i);export{H as water};

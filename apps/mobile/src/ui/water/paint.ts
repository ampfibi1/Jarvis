import type { Ball } from './ball';
import { SHADER } from './shader';

const VERTEX = 'attribute vec2 at; void main() { gl_Position = vec4(at, 0.0, 1.0); }';

export type Paint = (ball: Ball, width: number, height: number, unit: number) => void;

/** Prepares a WebGL context to draw water. Throws where the graphics chip cannot do it. */
export function painter(gl: WebGLRenderingContext): Paint {
  const program = gl.createProgram();
  for (const [kind, text] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, SHADER],
  ] as const) {
    const shader = gl.createShader(kind);
    if (!program || !shader) throw new Error('no graphics');
    gl.shaderSource(shader, text);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.bindAttribLocation(program, 0, 'at');
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    throw new Error(`the water cannot be drawn: ${gl.getProgramInfoLog(program) ?? ''}`);
  }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.disable(gl.BLEND);

  const names = ['size', 'down', 'unit', 'middle', 'radius', 'clock', 'time', 'voice', 'busy', 'dense', 'asks', 'touch', 'pull', 'lit', 'deep'] as const;
  const at = Object.fromEntries(names.map((n) => [n, gl.getUniformLocation(program, `u_${n}`)])) as Record<
    (typeof names)[number],
    WebGLUniformLocation | null
  >;
  return ({ now, x, y, radius, clock, flow, voice, stir }, width, height, unit) => {
    gl.viewport(0, 0, width, height);
    gl.uniform2f(at.size, width / unit, height / unit);
    gl.uniform1f(at.down, 1);
    gl.uniform1f(at.unit, unit);
    gl.uniform2f(at.middle, x, y);
    gl.uniform1f(at.radius, radius);
    gl.uniform1f(at.clock, clock);
    gl.uniform1f(at.time, flow);
    gl.uniform1f(at.voice, voice);
    gl.uniform1f(at.busy, now.busy);
    gl.uniform1f(at.dense, now.dense);
    gl.uniform1f(at.asks, 0);
    gl.uniform3f(at.touch, ...stir);
    gl.uniform2f(at.pull, 0, 0);
    gl.uniform3f(at.lit, ...now.lit);
    gl.uniform3f(at.deep, ...now.deep);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
}

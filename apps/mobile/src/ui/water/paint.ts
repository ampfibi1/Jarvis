import { SHADER } from './shader';
import type { Stage } from './stage';

const VERTEX = 'attribute vec2 at; void main() { gl_Position = vec4(at, 0.0, 1.0); }';

export type Paint = (stage: Stage, width: number, height: number, unit: number) => void;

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

  const names = ['size', 'down', 'unit', 'time', 'body', 'lit', 'deep', 'wild', 'dense', 'ripple', 'drop', 'stem'] as const;
  const at = Object.fromEntries(names.map((n) => [n, gl.getUniformLocation(program, `u_${n}`)])) as Record<
    (typeof names)[number],
    WebGLUniformLocation | null
  >;
  return (stage, width, height, unit) => {
    const { now, water, drops, stems } = stage;
    water.spread(drops, stems);
    gl.viewport(0, 0, width, height);
    gl.uniform2f(at.size, width / unit, height / unit);
    gl.uniform1f(at.down, 1);
    gl.uniform1f(at.unit, unit);
    gl.uniform1f(at.time, stage.flow);
    gl.uniform4f(at.body, ...stage.body);
    gl.uniform3f(at.lit, ...now.lit);
    gl.uniform3f(at.deep, ...now.deep);
    gl.uniform1f(at.wild, now.wild);
    gl.uniform1f(at.dense, now.dense);
    gl.uniform1fv(at.ripple, water.heights);
    gl.uniform4fv(at.drop, drops);
    gl.uniform3fv(at.stem, stems);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
}

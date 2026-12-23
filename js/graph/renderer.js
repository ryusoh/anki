/**
 * @typedef {(start: number, end: number) => void} DrawEdges
 * @typedef {(presented: boolean) => void} FrameDone
 */

// Limit queued work on slow GPUs so navigation can interrupt large graphs.
const MIN_BATCH = 8192;

/**
 * Render offscreen and present a complete bitmap once WebGL signals readiness.
 * @param {typeof import("three").WebGLRenderer} Renderer
 */
export function createGraphRenderer(Renderer) {
  const options = { antialias: true, alpha: false };
  const surface =
    typeof globalThis.OffscreenCanvas?.prototype.transferToImageBitmap ===
    "function"
      ? new globalThis.OffscreenCanvas(1, 1)
      : null;
  const gl = surface?.getContext("webgl2", {
    ...options,
    preserveDrawingBuffer: true,
  });
  const canvas = gl && document.createElement("canvas");
  const display = canvas?.getContext("bitmaprenderer", { alpha: false });

  if (!surface || !gl || !canvas || !display) {
    const renderer = new Renderer(options);
    return {
      renderer,
      canvas: renderer.domElement,
      resize: renderer.setSize.bind(renderer),
      /** @param {number} count @param {DrawEdges} draw @param {FrameDone} done */
      render(count, draw, done) {
        draw(0, count);
        done(true);
      },
    };
  }

  const renderer = new Renderer({ ...options, canvas: surface, context: gl });
  let generation = 0;
  let batch = MIN_BATCH;
  return {
    renderer,
    canvas,
    /** @param {number} width @param {number} height */
    resize(width, height) {
      generation++;
      canvas.width = width;
      canvas.height = height;
      renderer.setSize(width, height, false);
    },
    /** @param {number} count @param {DrawEdges} draw @param {FrameDone} done */
    render(count, draw, done) {
      const size = generation;
      let end = 0;
      let started = 0;
      /** @type {WebGLSync | null} */
      let fence;
      const submit = () => {
        started = performance.now();
        const start = end;
        end = Math.min(start + batch, count);
        draw(start, end);
        fence = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
        gl.flush();
        setTimeout(poll, 0);
      };
      const poll = () => {
        if (
          fence &&
          size === generation &&
          gl.clientWaitSync(fence, 0, 0) === gl.TIMEOUT_EXPIRED
        ) {
          setTimeout(poll, 4);
          return;
        }
        gl.deleteSync(fence);
        if (size !== generation || gl.isContextLost()) {
          done(false);
          return;
        }
        // Grow toward a single draw on fast devices.
        const elapsed = performance.now() - started;
        if (elapsed < 16 && batch < count) batch *= 2;
        if (elapsed > 64 && batch > MIN_BATCH) batch /= 2;
        if (end < count) {
          submit();
          return;
        }
        display.transferFromImageBitmap(surface.transferToImageBitmap());
        done(true);
      };
      submit();
    },
  };
}

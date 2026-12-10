(function (
  /** @type {Window & Record<string, unknown>} */ root,
  /** @type {(win: Window, doc: Document) => unknown} */ factory,
) {
  root.Sketch =
    /** @type {{create(options?: Record<string, unknown>): SketchInstance}} */ (
      factory(root, root.document)
    );
})(
  /** @type {Window & Record<string, unknown>} */ (
    /** @type {unknown} */ (window)
  ),
  function (window, document) {
    "use strict";

    /**
     * Options bag accepted by Sketch.create/augment.
     * @typedef {Object} SketchOptions
     * @property {boolean} [fullscreen]
     * @property {boolean} [autostart]
     * @property {boolean} [autoclear]
     * @property {boolean} [autopause]
     * @property {boolean} [autoresize]
     * @property {HTMLElement | null} [container]
     * @property {number} [interval]
     * @property {boolean} [globals]
     * @property {boolean} [retina]
     * @property {string} [type]
     * @property {HTMLElement | HTMLCanvasElement | null} [element]
     * @property {unknown} [context]
     */

    /**
     * The sketch context: a canvas 2D context (or DOM element) augmented with
     * Sketch state and lifecycle hooks. User hooks (setup/draw/event handlers)
     * ride the string index signature.
     * @typedef {Object} SketchContextBase
     * @property {HTMLElement} element
     * @property {string} type
     * @property {boolean} running
     * @property {boolean} dragging
     * @property {boolean} fullscreen
     * @property {boolean} autostart
     * @property {boolean} autoclear
     * @property {boolean} autopause
     * @property {boolean} autoresize
     * @property {boolean} retina
     * @property {number} interval
     * @property {number} millis
     * @property {number} now
     * @property {number} dt
     * @property {number} width
     * @property {number} height
     * @property {number} _offsetX
     * @property {number} _offsetY
     * @property {CSSStyleDeclaration} style
     * @property {unknown} [canvas]
     * @property {Record<string, unknown>[]} touches
     * @property {{x: number, y: number, ox: number, oy: number, dx: number, dy: number}} mouse
     * @property {Record<string, boolean>} keys
     * @property {(...args: unknown[]) => unknown} [setup]
     * @property {(...args: unknown[]) => unknown} [resize]
     * @property {(...args: unknown[]) => unknown} [update]
     * @property {(...args: unknown[]) => unknown} [draw]
     * @property {() => void} destroy
     * @property {() => void} toggle
     * @property {() => void} clear
     * @property {() => void} start
     * @property {() => void} stop
     * @property {() => void} save
     * @property {(x: number, y: number) => void} scale
     * @property {() => void} restore
     * @property {(x: number, y: number, w: number, h: number) => void} clearRect
     */

    /**
     * Context plus the dynamic user-hook bag.
     * @typedef {SketchContextBase & Record<string, unknown>} SketchContext
     */

    /**
     * Pointer/touch position state.
     * @typedef {Object} PointerState
     * @property {number} [pageX]
     * @property {number} [pageY]
     * @property {number} [x]
     * @property {number} [y]
     * @property {number} [ox]
     * @property {number} [oy]
     * @property {number} [dx]
     * @property {number} [dy]
     */

    const M = Math,
      doc = document,
      win = window;
    const CANVAS = "canvas",
      WEBGL = "webgl",
      DOM = "dom",
      HAS_SKETCH = "__hasSketch";
    /** @type {SketchContext[]} */
    const instances = [];
    /** @type {SketchOptions} */
    const defaults = {
      fullscreen: true,
      autostart: true,
      autoclear: true,
      autopause: true,
      container: doc.body,
      interval: 1,
      globals: true,
      retina: false,
      type: CANVAS,
    };
    const keyMap = {
      8: "BACKSPACE",
      9: "TAB",
      13: "ENTER",
      16: "SHIFT",
      27: "ESCAPE",
      32: "SPACE",
      37: "LEFT",
      38: "UP",
      39: "RIGHT",
      40: "DOWN",
    };
    /**
     * @param {unknown} o
     * @returns {boolean}
     */
    function isArray(o) {
      return Object.prototype.toString.call(o) === "[object Array]";
    }
    /**
     * @param {unknown} o
     * @returns {boolean}
     */
    function isFunction(o) {
      return typeof o === "function";
    }
    /**
     * @param {unknown} o
     * @returns {boolean}
     */
    function isNumber(o) {
      return typeof o === "number";
    }
    /**
     * @param {unknown} o
     * @returns {boolean}
     */
    function isString(o) {
      return typeof o === "string";
    }
    /**
     * @param {number} code
     * @returns {string}
     */
    function keyName(code) {
      const named = /** @type {Record<number, string>} */ (keyMap);
      return named[code] || String.fromCharCode(code);
    }
    /**
     * @param {Record<string, unknown>} t
     * @param {Record<string, unknown>} s
     * @param {boolean} [o]
     * @returns {Record<string, unknown>}
     */
    function extend(t, s, o) {
      for (const k in s) {
        if (o || !(k in t)) {
          t[k] = s[k];
        }
      }
      return t;
    }
    /**
     * @param {(...args: unknown[]) => unknown} m
     * @param {unknown} c
     * @returns {(...args: unknown[]) => unknown}
     */
    function proxy(m, c) {
      return function (...args) {
        m.apply(c, args);
      };
    }
    /**
     * @param {Record<string, unknown>} t
     * @returns {Record<string, unknown>}
     */
    function clone(t) {
      /** @type {Record<string, unknown>} */
      const o = {};
      for (const k in t) {
        o[k] = isFunction(t[k])
          ? proxy(/** @type {(...args: unknown[]) => unknown} */ (t[k]), t)
          : t[k];
      }
      return o;
    }
    /**
     * @param {SketchContext} context
     * @returns {SketchContext}
     */
    function ctor(context) {
      /** @type {number | null} */
      let request = null;
      /** @type {(e: Event) => void} */
      let handler = () => {};
      /** @type {Record<string, unknown> | null} */
      let target = null;
      /** @type {ParentNode | null} */
      let parent = null;
      /** @type {DOMRect | null} */
      let bounds = null;
      /** @type {number} */
      let index = 0;
      /** @type {string} */
      let suffix = "";
      /** @type {number} */
      let clock = 0;
      /** @type {unknown} */
      let node = null;
      /** @type {Record<string, unknown> | null} */
      let copy = null;
      /** @type {string} */
      let type = "";
      /** @type {string} */
      let key = "";
      /** @type {boolean} */
      let val = false;
      /** @type {number} */
      let min = 0;
      /** @type {number} */
      let max = 0;
      /** @type {number} */
      let w = 0;
      /** @type {number} */
      let h = 0;
      let counter = 0;
      /** @type {Record<string, unknown>[]} */
      const touches = [];
      let resized = false;
      let setup = false;
      const ratio = win.devicePixelRatio || 1;
      const isDiv = context.type === DOM,
        is2D = context.type === CANVAS;
      /** @type {PointerState} */
      const mouse = { x: 0, y: 0, ox: 0, oy: 0, dx: 0, dy: 0 };
      /** @type {unknown[]} */
      const eventMap = [
        context.element,
        pointer,
        "mousedown",
        "touchstart",
        pointer,
        "mousemove",
        "touchmove",
        pointer,
        "mouseup",
        "touchend",
        pointer,
        "click",
        pointer,
        "mouseout",
        pointer,
        "mouseover",
        doc,
        keypress,
        "keydown",
        "keyup",
        win,
        active,
        "focus",
        "blur",
        resize,
        "resize",
      ];
      /** @type {Record<string, boolean>} */
      const keys = {};
      for (const name of Object.values(keyMap)) {
        keys[name] = false;
      }
      /**
       * @param {unknown} m
       * @param {...unknown} args
       */
      function trigger(m, ...args) {
        if (isFunction(m)) {
          /** @type {(...fnArgs: unknown[]) => unknown} */ (m).apply(
            context,
            args,
          );
        }
      }
      /**
       * @param {boolean} on
       */
      function bind(on) {
        for (index = 0; index < eventMap.length; index++) {
          node = eventMap[index];
          if (isString(node)) {
            const method = (on ? "add" : "remove") + "EventListener";
            const listen =
              /** @type {(type: string, listener: (e: Event) => void, capture: boolean) => void} */ (
                /** @type {Record<string, unknown>} */ (
                  /** @type {unknown} */ (target)
                )[method]
              );
            listen.call(target, /** @type {string} */ (node), handler, false);
          } else if (isFunction(node)) {
            handler = /** @type {(e: Event) => void} */ (node);
          } else {
            target = /** @type {Record<string, unknown> | null} */ (node);
          }
        }
      }
      function update() {
        // The vendor-prefixed fallbacks above guarantee both are installed
        // before any instance runs.
        const cancelAF = /** @type {(id: number) => void} */ (cAF);
        const requestAF = /** @type {(cb: (t: number) => void) => number} */ (
          rAF
        );
        if (request !== null) cancelAF(request);
        request = requestAF(update);
        if (!setup) {
          trigger(context.setup);
          setup = isFunction(context.setup);
        }
        if (!resized) {
          trigger(context.resize);
          resized = isFunction(context.resize);
        }
        if (context.running && !counter) {
          clock = +new Date();
          context.dt = clock - context.now;
          context.millis += context.dt;
          context.now = clock;
          trigger(context.update);
          if (is2D) {
            if (context.retina) {
              context.save();
              context.scale(ratio, ratio);
            }
            if (context.autoclear) {
              context.clear();
            }
          }
          trigger(context.draw);
          if (is2D && context.retina) {
            context.restore();
          }
        }
        counter = ++counter % context.interval;
      }
      function resize() {
        target = /** @type {Record<string, unknown>} */ (
          /** @type {unknown} */ (isDiv ? context.style : context.canvas)
        );
        suffix = isDiv ? "px" : "";
        w = context.width;
        h = context.height;
        if (context.fullscreen) {
          h = win.innerHeight;
          w = win.innerWidth;
        }
        if (context.autoresize) {
          h = /** @type {number} */ (target.clientHeight);
          w = /** @type {number} */ (target.clientWidth);
        }
        if (context.retina && is2D && ratio) {
          const targetStyle = /** @type {CSSStyleDeclaration} */ (target.style);
          targetStyle.height = h + "px";
          targetStyle.width = w + "px";
          w *= ratio;
          h *= ratio;
        }
        if (target.height !== h) {
          target.height = h + suffix;
        }
        if (target.width !== w) {
          target.width = w + suffix;
        }
        if (setup) {
          trigger(context.resize);
        }
        // Bolt: Pre-calculate absolute document offsets during layout initialization/resize
        // rather than synchronously querying getBoundingClientRect on every pointer event.
        // This prevents severe layout thrashing and main-thread blocking during continuous
        // animations or fast mouse movements.
        if (context.element) {
          bounds = context.element.getBoundingClientRect();
          context._offsetX = bounds.left + (win.scrollX || win.pageXOffset);
          context._offsetY = bounds.top + (win.scrollY || win.pageYOffset);
        }
      }
      /**
       * @param {PointerState} t
       * @param {unknown} _tgt - unused; kept for call-site symmetry
       * @returns {PointerState}
       */
      function align(t, _tgt) {
        // Bolt: Read from cached offset properties to ensure O(1) continuous execution overhead.
        t.x = /** @type {number} */ (t.pageX) - (context._offsetX || 0);
        t.y = /** @type {number} */ (t.pageY) - (context._offsetY || 0);
        return t;
      }
      /**
       * @param {PointerState} t
       * @param {PointerState} [tgt]
       * @returns {PointerState}
       */
      function augment(t, tgt) {
        const targetState = tgt || {};
        align(t, context.element);
        targetState.ox = targetState.x || t.x;
        targetState.oy = targetState.y || t.y;
        targetState.x = t.x;
        targetState.y = t.y;
        targetState.dx =
          /** @type {number} */ (targetState.x) -
          /** @type {number} */ (targetState.ox);
        targetState.dy =
          /** @type {number} */ (targetState.y) -
          /** @type {number} */ (targetState.oy);
        return targetState;
      }
      /**
       * @param {Event} e
       * @returns {Record<string, unknown>}
       */
      function process(e) {
        e.preventDefault();
        copy = clone(
          /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (e)),
        );
        copy.originalEvent = e;
        if (copy.touches) {
          const copyTouches = /** @type {PointerState[]} */ (copy.touches);
          touches.length = copyTouches.length;
          for (index = 0; index < copyTouches.length; index++) {
            touches[index] = augment(copyTouches[index], touches[index]);
          }
        } else {
          touches.length = 0;
          touches[0] = augment(/** @type {PointerState} */ (copy), mouse);
        }
        extend(
          /** @type {Record<string, unknown>} */ (
            /** @type {unknown} */ (mouse)
          ),
          touches[0],
          true,
        );
        return copy;
      }
      // Bolt: Pre-compute event map lookup to O(1) instead of O(N) indexOf in high-frequency handler.
      /** @type {Record<string, number>} */
      const eventIndexMap = {};
      for (let i = 0; i < eventMap.length; i++) {
        if (typeof eventMap[i] === "string") {
          eventIndexMap[/** @type {string} */ (eventMap[i])] = i;
        }
      }

      /**
       * @param {Event} e
       */
      function pointer(e) {
        const evt = process(e);
        type = /** @type {string} */ (evt.type);
        const idx = eventIndexMap[type];
        min = (idx !== undefined ? idx : -1) - 1;
        max = min + 1;
        if (/down|start/.test(type)) {
          context.dragging = true;
        } else if (/up|end/.test(type)) {
          context.dragging = false;
        }

        while (min) {
          isString(eventMap[min])
            ? trigger(context[/** @type {string} */ (eventMap[min--])], evt)
            : isString(eventMap[max])
              ? trigger(context[/** @type {string} */ (eventMap[max++])], evt)
              : (min = 0);
        }
      }
      /**
       * @param {Event} e
       */
      function keypress(e) {
        const keyboardEvent = /** @type {KeyboardEvent} */ (e);
        key = String(keyboardEvent.keyCode);
        val = e.type === "keyup";

        keys[key] = !val;
        keys[keyName(keyboardEvent.keyCode)] = !val;
        trigger(context[e.type], e);
      }
      /**
       * @param {Event} e
       */
      function active(e) {
        if (context.autopause) {
          (e.type === "blur" ? stop : start)();
        }
        trigger(context[e.type], e);
      }
      function start() {
        context.now = +new Date();
        context.running = true;
      }
      function stop() {
        context.running = false;
      }
      function toggle() {
        (context.running ? stop : start)();
      }
      function clear() {
        if (is2D) {
          context.clearRect(0, 0, context.width, context.height);
        }
      }
      function destroy() {
        parent = context.element.parentNode;
        index = instances.indexOf(context);
        if (parent) {
          /** @type {Node} */ (parent).removeChild(context.element);
        }
        if (~index) {
          instances.splice(index, 1);
        }
        bind(false);
        stop();
      }
      extend(context, {
        touches: touches,
        mouse: mouse,
        keys: keys,
        dragging: false,
        running: false,
        millis: 0,
        now: NaN,
        dt: NaN,
        destroy: destroy,
        toggle: toggle,
        clear: clear,
        start: start,
        stop: stop,
      });
      instances.push(context);
      return (
        context.autostart && start(),
        bind(true),
        resize(),
        update(),
        context
      );
    }
    const Sketch = {
      CANVAS: CANVAS,
      WEB_GL: WEBGL,
      WEBGL: WEBGL,
      DOM: DOM,
      instances: instances,
      /**
       * @param {Record<string, unknown>} context
       */
      install: function (context) {
        if (!context[HAS_SKETCH]) {
          const P =
            "E LN10 LN2 LOG2E LOG10E PI SQRT1_2 SQRT2 abs acos asin atan ceil cos exp floor log round sin sqrt tan atan2 pow max min".split(
              " ",
            );
          const mathProps = /** @type {Record<string, unknown>} */ (
            /** @type {unknown} */ (M)
          );
          for (let i = 0; i < P.length; i++) {
            context[P[i]] = mathProps[P[i]];
          }
          extend(context, {
            TWO_PI: M.PI * 2,
            HALF_PI: M.PI / 2,
            QUATER_PI: M.PI / 4,
            /**
             * @param {unknown} min
             * @param {unknown} [max]
             */
            random: function (min, max) {
              if (isArray(min)) {
                const arr = /** @type {unknown[]} */ (min);
                return arr[~~(M.random() * arr.length)];
              }
              let lo = /** @type {number} */ (min);
              let hi = max;
              if (!isNumber(hi)) {
                hi = lo || 1;
                lo = 0;
              }
              const hiNum = /** @type {number} */ (hi);
              return lo + M.random() * (hiNum - lo);
            },
            /**
             * @param {number} min
             * @param {number} max
             * @param {number} a
             */
            lerp: function (min, max, a) {
              return min + a * (max - min);
            },
            /**
             * @param {number} num
             * @param {number} minA
             * @param {number} maxA
             * @param {number} minB
             * @param {number} maxB
             */
            map: function (num, minA, maxA, minB, maxB) {
              return ((num - minA) / (maxA - minA)) * (maxB - minB) + minB;
            },
          });
          context[HAS_SKETCH] = true;
        }
      },
      /**
       * @param {SketchOptions} [options]
       * @returns {SketchContext}
       */
      create: function (options) {
        options = /** @type {SketchOptions} */ (
          extend(
            /** @type {Record<string, unknown>} */ (
              /** @type {unknown} */ (options || {})
            ),
            /** @type {Record<string, unknown>} */ (
              /** @type {unknown} */ (defaults)
            ),
          )
        );
        if (options.globals) {
          Sketch.install(
            /** @type {Record<string, unknown>} */ (
              /** @type {unknown} */ (window)
            ),
          );
        }
        options.element =
          options.element ||
          doc.createElement(options.type === DOM ? "div" : "canvas");
        element = options.element;
        const el = /** @type {HTMLCanvasElement} */ (
          /** @type {unknown} */ (element)
        );
        options.context =
          options.context ||
          (function () {
            switch (options.type) {
              case CANVAS:
                return el.getContext(
                  "2d",
                  /** @type {CanvasRenderingContext2DSettings} */ (
                    /** @type {unknown} */ (options)
                  ),
                );
              case WEBGL:
                return (
                  el.getContext(
                    "webgl",
                    /** @type {WebGLContextAttributes} */ (
                      /** @type {unknown} */ (options)
                    ),
                  ) || el.getContext("experimental-webgl", options)
                );
              case DOM: {
                const elRecord = /** @type {Record<string, unknown>} */ (
                  /** @type {unknown} */ (el)
                );
                elRecord.canvas = el;
                return elRecord;
              }
            }
          })();
        context = /** @type {SketchContext} */ (options.context);
        const container = /** @type {HTMLElement} */ (
          /** @type {unknown} */ (options.container || doc.body)
        );
        container.appendChild(/** @type {HTMLElement} */ (element));
        return Sketch.augment(context, options);
      },
      /**
       * @param {SketchContext} context
       * @param {SketchOptions} [options]
       * @returns {SketchContext}
       */
      augment: function (context, options) {
        options = /** @type {SketchOptions} */ (
          extend(
            /** @type {Record<string, unknown>} */ (
              /** @type {unknown} */ (options || {})
            ),
            /** @type {Record<string, unknown>} */ (
              /** @type {unknown} */ (defaults)
            ),
          )
        );
        options.element = /** @type {HTMLElement} */ (
          /** @type {unknown} */ (context.canvas || context)
        );
        options.element.className += " sketch";
        extend(
          context,
          /** @type {Record<string, unknown>} */ (
            /** @type {unknown} */ (options)
          ),
          true,
        );
        return ctor(context);
      },
    };
    /** @type {HTMLElement | HTMLCanvasElement | null} */
    let element = null;
    /** @type {SketchContext | null} */
    let context = null;
    const vendors = ["ms", "moz", "webkit", "o"];
    const scope = /** @type {Record<string, unknown>} */ (
      /** @type {unknown} */ (window)
    );
    let then = 0;
    const a = "AnimationFrame";
    const b = "request" + a;
    const c = "cancel" + a;
    /**
     * @type {((cb: (t: number) => void) => number) | undefined}
     */
    let rAF;
    /**
     * @type {((id: number) => void) | undefined}
     */
    let cAF;
    for (let i = 0; i < vendors.length; i++) {
      if (!rAF) {
        rAF = /** @type {(cb: (t: number) => void) => number} */ (
          scope[vendors[i] + "Request" + a]
        );
      }
      if (!cAF) {
        cAF = /** @type {(id: number) => void} */ (
          scope[vendors[i] + "Cancel" + a]
        );
      }
    }
    if (!rAF) {
      rAF = function (cb) {
        const now = +new Date(),
          dt = M.max(0, 16 - (now - then)),
          id = setTimeout(function () {
            cb(now + dt);
          }, dt);
        then = now + dt;
        return id;
      };
    }
    if (!cAF) {
      cAF = function (id) {
        clearTimeout(id);
      };
    }

    scope[b] = rAF;

    scope[c] = cAF;
    return Sketch;
  },
);

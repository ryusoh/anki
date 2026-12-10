// Minimal surface of the `three` module used by js/graph/graph.js and
// js/ui/tableGlassEffect.js. The runtime library loads from the vendor
// import map (no npm package), so these declarations model only what the
// first-party code touches.

declare module "three" {
  export class Color {
    constructor(color?: string | number);
    r: number;
    g: number;
    b: number;
    setHSL(h: number, s: number, l: number): this;
  }

  export class Vector3 {
    constructor(x?: number, y?: number, z?: number);
    x: number;
    y: number;
    z: number;
    set(x: number, y: number, z: number): this;
    divideScalar(scalar: number): this;
    addScaledVector(vector: Vector3, scale: number): this;
    crossVectors(a: Vector3, b: Vector3): this;
    normalize(): this;
  }

  export class BufferAttribute {
    constructor(array: ArrayLike<number>, itemSize: number);
    needsUpdate: boolean;
    setUsage(usage: number): this;
  }

  export class BufferGeometry {
    attributes: Record<string, BufferAttribute>;
    setAttribute(name: string, attribute: BufferAttribute): void;
    setDrawRange(start: number, count: number): void;
    dispose(): void;
  }

  export class Material {
    dispose(): void;
  }

  export interface ShaderMaterialParams {
    uniforms?: Record<string, { value: number }>;
    vertexShader?: string;
    fragmentShader?: string;
    transparent?: boolean;
    depthWrite?: boolean;
    depthTest?: boolean;
    blending?: number;
  }

  export class ShaderMaterial extends Material {
    constructor(params?: ShaderMaterialParams);
    uniforms: Record<string, { value: number }>;
  }

  export class LineBasicMaterial extends Material {
    constructor(params?: {
      color?: number;
      transparent?: boolean;
      opacity?: number;
      depthWrite?: boolean;
    });
  }

  export class Object3D {
    position: Vector3;
    rotation: { x: number; y: number; z: number };
    add(...objects: Object3D[]): this;
  }

  export class Scene extends Object3D {
    background: unknown;
  }

  export class PerspectiveCamera extends Object3D {
    constructor(fov: number, aspect: number, near: number, far: number);
    aspect: number;
    up: Vector3;
    getWorldDirection(target: Vector3): Vector3;
    updateProjectionMatrix(): void;
  }

  export class WebGLRenderer {
    constructor(params?: { antialias?: boolean; alpha?: boolean });
    domElement: HTMLCanvasElement;
    setSize(width: number, height: number): void;
    setPixelRatio(ratio: number): void;
    render(scene: Scene, camera: PerspectiveCamera): void;
  }

  export class Points extends Object3D {
    constructor(geometry: BufferGeometry, material: ShaderMaterial);
    material: ShaderMaterial;
  }

  export class LineSegments extends Object3D {
    constructor(geometry: BufferGeometry, material: Material);
  }

  export class Texture {
    encoding: number;
  }

  export class TextureLoader {
    load(
      url: string,
      onLoad?: (texture: Texture) => void,
      onProgress?: unknown,
      onError?: (error: unknown) => void,
    ): void;
  }

  export const sRGBEncoding: number;
  export const DynamicDrawUsage: number;
  export const AdditiveBlending: number;
}

declare module "three/examples/jsm/controls/OrbitControls.js" {
  import { PerspectiveCamera, Vector3 } from "three";

  export class OrbitControls {
    constructor(camera: PerspectiveCamera, domElement: HTMLElement);
    enableDamping: boolean;
    autoRotate: boolean;
    autoRotateSpeed: number;
    minDistance: number;
    maxDistance: number;
    target: Vector3;
    update(): void;
  }
}

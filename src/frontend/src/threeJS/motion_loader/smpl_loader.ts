import { BufferAttribute, BufferGeometry, Mesh, MeshNormalMaterial, Scene } from 'three';

interface SMPLManifest {
  version: 1;
  fps: number;
  frame_count: number;
  vertex_count: number;
  vertices: string;
  faces: number[];
}

function parse_manifest(value: unknown, frameCount: number): SMPLManifest {
  if (!value || typeof value !== 'object') throw new Error('Invalid SMPL manifest');
  const data = value as Record<string, unknown>;
  if (
    data.version !== 1 ||
    typeof data.fps !== 'number' ||
    !Number.isFinite(data.fps) ||
    data.fps <= 0 ||
    data.frame_count !== frameCount ||
    typeof data.vertex_count !== 'number' ||
    !Number.isSafeInteger(data.vertex_count) ||
    data.vertex_count < 3 ||
    typeof data.vertices !== 'string' ||
    !/^[\w.-]+\.bin$/.test(data.vertices) ||
    !Array.isArray(data.faces) ||
    data.faces.length === 0 ||
    data.faces.length % 3 !== 0 ||
    !data.faces.every(
      (index: unknown) =>
        typeof index === 'number' && Number.isInteger(index) && index >= 0 && index < (data.vertex_count as number),
    )
  ) {
    throw new Error('Invalid SMPL metadata, topology or frame count');
  }
  return data as unknown as SMPLManifest;
}

/** Owns one baked body mesh; playback remains owned by the existing NPY player. */
export class SMPL_loader {
  private mesh: Mesh<BufferGeometry, MeshNormalMaterial> | null = null;
  private vertices = new Float32Array();
  private vertex_count = 0;

  constructor(private readonly scene: Scene) {}

  async load(fileUrl: string, frameCount: number, signal: AbortSignal): Promise<number | null> {
    const response = await fetch(fileUrl, { signal });
    if (response.status === 404) return null;
    if (!response.ok) throw new Error(`SMPL manifest request failed: ${response.status}`);
    const manifest = parse_manifest(await response.json(), frameCount);
    const binaryUrl = fileUrl.slice(0, fileUrl.lastIndexOf('/') + 1) + manifest.vertices;
    const binary = await fetch(binaryUrl, { signal });
    if (!binary.ok) throw new Error(`SMPL vertices request failed: ${binary.status}`);
    const buffer = await binary.arrayBuffer();
    signal.throwIfAborted();
    const expectedBytes = frameCount * manifest.vertex_count * 3 * 4;
    if (!Number.isSafeInteger(expectedBytes) || buffer.byteLength !== expectedBytes) {
      throw new Error('SMPL vertex buffer size does not match metadata');
    }
    // The on-disk format is explicitly little endian, independent of the browser host.
    const view = new DataView(buffer);
    const littleEndianHost = new Uint8Array(new Uint32Array([1]).buffer)[0] === 1;
    // Keep one buffer for long recordings rather than duplicating the entire mesh sequence.
    this.vertices = new Float32Array(buffer);
    for (let i = 0; i < this.vertices.length; i++) {
      const coordinate = littleEndianHost ? this.vertices[i] : view.getFloat32(i * 4, true);
      if (!Number.isFinite(coordinate)) throw new Error('SMPL vertices contain non-finite coordinates');
      if (!littleEndianHost) this.vertices[i] = coordinate;
    }
    this.vertex_count = manifest.vertex_count;
    const geometry = new BufferGeometry();
    geometry.setIndex(manifest.faces);
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(this.vertex_count * 3), 3));
    this.mesh = new Mesh(geometry, new MeshNormalMaterial());
    this.mesh.name = 'smpl_body';
    this.update(0);
    this.scene.add(this.mesh);
    return manifest.fps;
  }

  has_mesh(): boolean {
    return this.mesh !== null;
  }

  set_opacity(opacity: number): void {
    if (!this.mesh) return;
    const material = this.mesh.material;
    const transparent = opacity < 1;
    if (material.transparent !== transparent) {
      material.transparent = transparent;
      material.needsUpdate = true;
    }
    material.opacity = opacity;
    material.depthWrite = !transparent;
  }

  set_wireframe(enabled: boolean): void {
    if (this.mesh) this.mesh.material.wireframe = enabled;
  }

  set_visible(visible: boolean): void {
    if (this.mesh) this.mesh.visible = visible;
  }

  update(frameIndex: number): void {
    if (!this.mesh) return;
    const position = this.mesh.geometry.getAttribute('position');
    const start = frameIndex * this.vertex_count * 3;
    (position.array as Float32Array).set(this.vertices.subarray(start, start + this.vertex_count * 3));
    position.needsUpdate = true;
    this.mesh.geometry.computeVertexNormals();
    this.mesh.geometry.computeBoundingSphere();
  }

  dispose(): void {
    if (this.mesh) {
      this.scene.remove(this.mesh);
      this.mesh.geometry.dispose();
      this.mesh.material.dispose();
      this.mesh = null;
    }
    this.vertices = new Float32Array();
  }
}

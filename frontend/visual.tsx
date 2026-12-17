import { useEffect, useRef } from 'react'
import { BufferGeometry, Line, LineBasicMaterial, OrthographicCamera, Scene, Vector3, WebGLRenderer } from 'three'

export default function Ambient() {
  const host = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const node = host.current
    if (!node || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    let renderer: WebGLRenderer
    try { renderer = new WebGLRenderer({ alpha: true, antialias: true }) } catch { return }
    const scene = new Scene()
    const camera = new OrthographicCamera(-10, 10, 6, -6, 0.1, 30)
    camera.position.z = 10
    const material = new LineBasicMaterial({ color: 0x66c6a8, transparent: true, opacity: 0.17 })
    const geometries: BufferGeometry[] = []
    for (let row = 0; row < 15; row++) {
      const vertices = Array.from({ length: 121 }, (_, i) => {
        const t = i / 120 * Math.PI * 2
        const radius = (row + 2) * 0.47
        return new Vector3(Math.cos(t) * radius * (1.28 + 0.17 * Math.sin(t * 3 + row * 0.1)) + 4, Math.sin(t) * radius * (0.65 + 0.12 * Math.cos(t * 2)) - 1.3, 0)
      })
      const geometry = new BufferGeometry().setFromPoints(vertices)
      geometries.push(geometry); scene.add(new Line(geometry, material))
    }
    node.append(renderer.domElement)
    const render = () => { renderer.setSize(node.clientWidth, node.clientHeight); renderer.render(scene, camera) }
    const observer = new ResizeObserver(render)
    observer.observe(node); render()
    return () => { observer.disconnect(); geometries.forEach(geometry => geometry.dispose()); material.dispose(); renderer.dispose(); renderer.domElement.remove() }
  }, [])
  return <div className="ambient" ref={host} aria-hidden="true" />
}

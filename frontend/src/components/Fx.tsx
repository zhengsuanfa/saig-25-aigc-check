import { useEffect, useRef, useState } from 'react'

/**
 * Light, decorative WebGL effects (three.js, loaded only on demand):
 *   - "scan": a soft emerald band sweeping over the artwork while the local OCR runs, then one closing sweep
 *   - "flow": small dots travelling along a line (write → copy → independent reader) while readback runs
 *
 * Rules: never blocks clicks or focus (pointer-events: none, aria-hidden, no tabIndex); never part of any copy,
 * export or metadata (it is a sibling DOM layer, the image pixels and downloads are untouched); static fallback when
 * WebGL is missing or three.js fails to load; honours prefers-reduced-motion; pauses while the tab is hidden or the
 * layer is off screen; disposes renderer, geometry, material and GL context on unmount.
 * data-fx-state = loading | webgl | static | reduced | paused | idle (read by the E2E fallback tests).
 */
export type FxVariant = 'scan' | 'flow'
type FxState = 'loading' | 'webgl' | 'static' | 'reduced' | 'paused' | 'idle'

function webglAvailable(): boolean {
  try {
    const c = document.createElement('canvas')
    return !!(c.getContext('webgl2') || c.getContext('webgl'))
  } catch {
    return false
  }
}

function prefersReduced(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

const VERT = `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`

// scan: one band, a faint dot grid revealed just behind it; alpha stays low so recognition boxes remain readable
const SCAN_FRAG = `
precision mediump float;
varying vec2 vUv;
uniform float uTime; uniform float uAspect; uniform float uStrength;
void main() {
  float y = 1.0 - vUv.y;
  float pos = fract(uTime * 0.32);
  float d = y - pos;
  float band = exp(-pow(d * 22.0, 2.0)) * 0.55 + smoothstep(-0.18, 0.0, d) * step(d, 0.0) * 0.10;
  vec2 g = vec2(vUv.x * uAspect, vUv.y) * 38.0;
  vec2 f = abs(fract(g) - 0.5);
  float dots = smoothstep(0.10, 0.0, length(f)) * smoothstep(-0.22, 0.0, d) * step(d, 0.0) * 0.35;
  float a = (band + dots) * uStrength;
  gl_FragColor = vec4(0.10, 0.62, 0.42, a);
}`

// flow: dots moving left → right along the vertical centre, over a hairline track
const FLOW_FRAG = `
precision mediump float;
varying vec2 vUv;
uniform float uTime; uniform float uAspect; uniform float uStrength;
void main() {
  float dy = abs(vUv.y - 0.5);
  float x = fract(vUv.x * 6.0 - uTime * 0.9);
  float dx = (x - 0.5) / 6.0 * uAspect;
  float dotA = smoothstep(0.16, 0.0, length(vec2(dx, dy)));
  float track = smoothstep(0.03, 0.0, dy) * 0.25;
  gl_FragColor = vec4(0.06, 0.55, 0.38, (track + dotA * 0.85) * uStrength);
}`

export function Fx({ variant, active, className }: { variant: FxVariant; active: boolean; className?: string }) {
  const hostRef = useRef<HTMLDivElement>(null)
  const [state, setState] = useState<FxState>('loading')
  const activeRef = useRef(active)
  activeRef.current = active

  useEffect(() => {
    const host = hostRef.current
    if (!host) return
    if (prefersReduced()) { setState('reduced'); return }
    if (!webglAvailable()) { setState('static'); return }
    let disposed = false
    let cleanup: (() => void) | null = null
    import('./fx-three')
      .then((THREE) => {
        if (disposed) return
        let renderer: InstanceType<typeof THREE.WebGLRenderer>
        try {
          renderer = new THREE.WebGLRenderer({ alpha: true, antialias: false, premultipliedAlpha: false, powerPreference: 'low-power' })
        } catch {
          setState('static')
          return
        }
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
        renderer.setClearColor(0x000000, 0)
        const canvas = renderer.domElement
        canvas.setAttribute('aria-hidden', 'true')
        canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none;'
        host.appendChild(canvas)
        const scene = new THREE.Scene()
        const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
        const geometry = new THREE.PlaneGeometry(2, 2)
        const uniforms = { uTime: { value: 0 }, uAspect: { value: 1 }, uStrength: { value: 0 } }
        const material = new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: variant === 'scan' ? SCAN_FRAG : FLOW_FRAG, uniforms, transparent: true, depthTest: false })
        scene.add(new THREE.Mesh(geometry, material))

        const resize = () => {
          const w = host.clientWidth, h = host.clientHeight
          if (!w || !h) return
          renderer.setSize(w, h, false)
          uniforms.uAspect.value = w / h
        }
        resize()
        const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null
        ro?.observe(host)

        let visible = !document.hidden
        let onScreen = true
        let raf = 0
        let last = performance.now()
        let t = 0
        let strength = 0
        const frame = (now: number) => {
          raf = 0
          const dt = Math.min(0.05, (now - last) / 1000)
          last = now
          // fade in while active, finish the current sweep and fade out when the work is done
          const target = activeRef.current ? 1 : 0
          strength += (target - strength) * Math.min(1, dt * 4)
          t += dt
          uniforms.uTime.value = t
          uniforms.uStrength.value = strength
          renderer.render(scene, camera)
          if (!activeRef.current && strength < 0.01) {
            setState('idle')
            return // nothing to draw: stop the loop until active again
          }
          schedule()
        }
        const schedule = () => {
          if (raf || !visible || !onScreen || disposed) return
          raf = requestAnimationFrame(frame)
        }
        const wake = () => {
          last = performance.now()
          setState(visible && onScreen ? 'webgl' : 'paused')
          schedule()
        }
        const onVis = () => {
          visible = !document.hidden
          if (!visible && raf) { cancelAnimationFrame(raf); raf = 0 }
          wake()
        }
        document.addEventListener('visibilitychange', onVis)
        const io = typeof IntersectionObserver !== 'undefined'
          ? new IntersectionObserver((es) => { onScreen = es.some((e) => e.isIntersecting); if (!onScreen && raf) { cancelAnimationFrame(raf); raf = 0 } wake() })
          : null
        io?.observe(host)
        ;(host as any).__fxWake = wake
        wake()

        cleanup = () => {
          if (raf) cancelAnimationFrame(raf)
          document.removeEventListener('visibilitychange', onVis)
          io?.disconnect()
          ro?.disconnect()
          geometry.dispose()
          material.dispose()
          renderer.dispose()
          renderer.forceContextLoss()
          canvas.remove()
          delete (host as any).__fxWake
        }
      })
      .catch(() => { if (!disposed) setState('static') })
    return () => {
      disposed = true
      cleanup?.()
    }
  }, [variant])

  // restart the loop when a new run starts
  useEffect(() => {
    const wake = (hostRef.current as any)?.__fxWake as (() => void) | undefined
    if (active && wake) wake()
  }, [active])

  return (
    <div ref={hostRef} className={`fx-layer fx-${variant} ${className || ''}`} aria-hidden="true" data-fx-state={state} data-fx-active={String(active)}
      data-testid={`fx-${variant}`}>
      {(state === 'static' || state === 'reduced') && active && <div className={`fx-static fx-static-${variant}`} />}
    </div>
  )
}

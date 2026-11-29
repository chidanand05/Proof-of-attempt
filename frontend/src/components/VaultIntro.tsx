import { useEffect, useRef, useState } from 'react'
import { motion } from 'motion/react'
import type { BufferGeometry, NormalBufferAttributes } from 'three'

const DURATION = 10800
const SESSION_KEY = 'poa-antique-intro-v2'
const phases = ['SOME ATTEMPTS DESERVE TO SURVIVE.', 'UNLOCKING THE ARCHIVE.', 'EVERY ATTEMPT LEAVES A TRACE.', 'FROM PHYSICAL RECORD. TO DIGITAL PROOF.']
export function shouldPlayIntro() {
  if (typeof window === 'undefined' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return false
  if (location.hash && location.hash !== '#home') return false
  try { return sessionStorage.getItem(SESSION_KEY) !== 'seen' } catch { return true }
}

export default function VaultIntro({ onComplete }: { onComplete: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const skip = useRef<HTMLButtonElement>(null)
  const start = useRef(performance.now())
  const complete = useRef(onComplete)
  complete.current = onComplete
  const [progress, setProgress] = useState(0)
  const [lightweight] = useState(() => window.matchMedia('(max-width: 767px)').matches)
  const [fallback, setFallback] = useState(lightweight)
  const phase = progress < 19 ? 0 : progress < 43 ? 1 : progress < 76 ? 2 : 3

  useEffect(() => {
    try { sessionStorage.setItem(SESSION_KEY, 'seen') } catch { /* Storage can be disabled; playback remains skippable. */ }
    const previous = document.activeElement as HTMLElement | null
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    skip.current?.focus({ preventScroll: true })
    const interval = window.setInterval(() => setProgress(Math.min(100, (performance.now() - start.current) / DURATION * 100)), 80)
    const timeout = window.setTimeout(() => complete.current(), DURATION)
    const media = window.matchMedia('(prefers-reduced-motion: reduce)')
    const reduce = () => { if (media.matches) complete.current() }
    media.addEventListener('change', reduce)
    return () => {
      clearInterval(interval); clearTimeout(timeout); media.removeEventListener('change', reduce)
      document.body.style.overflow = overflow
      requestAnimationFrame(() => {
        if (previous && previous !== document.body && previous.isConnected) previous.focus({ preventScroll: true })
        else document.querySelector<HTMLElement>('header a')?.focus({ preventScroll: true })
      })
    }
  }, [])

  useEffect(() => {
    if (lightweight) return
    let disposed = false
    let cleanup: (() => void) | undefined
    async function setup() {
      try {
        const THREE = await import('three')
        if (disposed || !canvas.current) return
        const renderer = new THREE.WebGLRenderer({ canvas: canvas.current, antialias: true, alpha: true, powerPreference: 'low-power' })
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, window.innerWidth < 768 ? 1.5 : 2))
        renderer.setClearColor(0x080808, 0)
        renderer.toneMapping = THREE.ACESFilmicToneMapping
        renderer.toneMappingExposure = 1.15
        renderer.shadowMap.enabled = true
        renderer.shadowMap.type = THREE.PCFSoftShadowMap
        const scene = new THREE.Scene()
        const camera = new THREE.PerspectiveCamera(30, 1, .1, 70)
        const metal = new THREE.MeshPhysicalMaterial({ color: 0x777872, metalness: .94, roughness: .32, anisotropy: .65, anisotropyRotation: Math.PI / 2 })
        const titanium = new THREE.MeshPhysicalMaterial({ color: 0xbfc0b8, metalness: .96, roughness: .24, anisotropy: .45 })
        const bronze = new THREE.MeshStandardMaterial({ color: 0x86633b, metalness: .88, roughness: .43 })
        const dark = new THREE.MeshStandardMaterial({ color: 0x282a29, metalness: .85, roughness: .4 })
        const black = new THREE.MeshStandardMaterial({ color: 0x080808, metalness: .2, roughness: .8 })
        const white = new THREE.MeshStandardMaterial({ color: 0xfff4d6, emissive: 0xffe3aa, emissiveIntensity: 0, transparent: true, opacity: 0 })
        // Local, seeded microtexture: brushed grain, hairline scratches, pores and oxidation.
        const textures: InstanceType<typeof THREE.CanvasTexture>[] = []
        let seed = 1938
        const random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296 }
        const makeTexture = (paint: (ctx: CanvasRenderingContext2D) => void) => {
          const surface = document.createElement('canvas'); surface.width = surface.height = 512
          const ctx = surface.getContext('2d')
          if (ctx) paint(ctx)
          const result = new THREE.CanvasTexture(surface); result.wrapS = result.wrapT = THREE.RepeatWrapping
          result.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy())
          textures.push(result); return result
        }
        const grain = makeTexture(ctx => {
          ctx.fillStyle = '#888888'; ctx.fillRect(0, 0, 512, 512)
          for (let i = 0; i < 2200; i++) {
            const gray = Math.floor(90 + random() * 90); ctx.strokeStyle = `rgba(${gray},${gray},${gray},.35)`; ctx.lineWidth = .25 + random() * .5
            const y = random() * 512; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(512, y + random() * .6); ctx.stroke()
          }
          for (let i = 0; i < 80; i++) {
            const x = random() * 512, y = random() * 512
            ctx.strokeStyle = i % 2 ? '#b3b3b366' : '#33333344'; ctx.lineWidth = .35
            ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + 8 + random() * 70, y + random() * 4); ctx.stroke()
          }
        })
        const patina = makeTexture(ctx => {
          ctx.fillStyle = '#b1a28a'; ctx.fillRect(0, 0, 512, 512)
          for (let i = 0; i < 5000; i++) {
            ctx.fillStyle = i % 5 ? '#342b1c12' : '#41504714'
            ctx.beginPath(); ctx.ellipse(random() * 512, random() * 512, random() * 12 + .5, random() * 5 + .5, random() * Math.PI, 0, Math.PI * 2); ctx.fill()
          }
        })
        patina.colorSpace = THREE.SRGBColorSpace
        for (const material of [metal, titanium, bronze, dark]) { material.bumpMap = grain; material.bumpScale = .006; material.envMapIntensity = 1.1 }
        bronze.map = patina
        const stoneMap = makeTexture(ctx => {
          const data = ctx.createImageData(512, 512)
          for (let y = 0; y < 512; y++) for (let x = 0; x < 512; x++) {
            const i = (y * 512 + x) * 4
            const v = 103 + Math.sin(x * .031 + Math.sin(y * .02) * 3) * 7 + Math.sin(y * .065) * 3 + random() * 24
            data.data[i] = v; data.data[i + 1] = v * .96; data.data[i + 2] = v * .89; data.data[i + 3] = 255
          }
          ctx.putImageData(data, 0, 0)
        })
        stoneMap.colorSpace = THREE.SRGBColorSpace; stoneMap.repeat.set(3, 2)
        const stone = new THREE.MeshStandardMaterial({ color: 0x55534e, map: stoneMap, bumpMap: stoneMap, bumpScale: .065, roughness: .92 })
        // Softbox reflections are captured once; no HDR downloads or per-frame environment captures.
        const studio = new THREE.Scene(); studio.background = new THREE.Color(0x151719)
        const panels: InstanceType<typeof THREE.Mesh>[] = []
        for (const [x, y, z, w, h, color] of [[-4, 2, 4, 2, 7, 0xe0e7ed], [4, 2, 2, .8, 6, 0xffffff], [0, 5, 0, 5, 1, 0xddd4c1], [1, 0, -4, 2, 3, 0x806344]]) {
          const panel = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide }))
          panel.position.set(x, y, z); panel.lookAt(0, 0, 0); studio.add(panel); panels.push(panel)
        }
        const pmrem = new THREE.PMREMGenerator(renderer)
        const environment = pmrem.fromScene(studio, .04)
        scene.environment = environment.texture; scene.environmentIntensity = .8
        panels.forEach(panel => { panel.geometry.dispose(); (panel.material as InstanceType<typeof THREE.Material>).dispose() }); pmrem.dispose()
        const vault = new THREE.Group(); scene.add(vault)
        const mesh = (geo: BufferGeometry<NormalBufferAttributes>, mat: InstanceType<typeof THREE.Material>, parent: InstanceType<typeof THREE.Object3D> = vault, x = 0, y = 0, z = 0) => {
          const item = new THREE.Mesh(geo, mat); item.position.set(x, y, z); item.castShadow = !mat.transparent; item.receiveShadow = !mat.transparent; parent.add(item); return item
        }
        const floor = mesh(new THREE.PlaneGeometry(30, 30), new THREE.MeshStandardMaterial({ color: 0x292824, map: stoneMap, bumpMap: stoneMap, bumpScale: .025, roughness: .57, metalness: .12 }), scene, 0, -2.45, -2)
        floor.rotation.x = -Math.PI / 2
        floor.castShadow = false
        // A true circular opening through a deep masonry wall, not a floating frame.
        const wall = new THREE.Shape()
        wall.moveTo(-7, -2.45); wall.lineTo(7, -2.45); wall.lineTo(7, 5); wall.lineTo(-7, 5); wall.closePath()
        const opening = new THREE.Path(); opening.absarc(0, 0, 2.04, 0, Math.PI * 2, true); wall.holes.push(opening)
        mesh(new THREE.ExtrudeGeometry(wall, { depth: 1.7, bevelEnabled: true, bevelSegments: 3, steps: 1, bevelSize: .045, bevelThickness: .035, curveSegments: 96 }), stone, vault, 0, 0, -1.8)
        for (const y of [-2.2, 2.4, 3.65]) mesh(new THREE.BoxGeometry(14, .018, .018), black, vault, 0, y, -.075)
        for (const x of [-3.4, 3.4]) mesh(new THREE.BoxGeometry(.016, 7.4, .018), black, vault, x, 1.25, -.075)
        mesh(new THREE.BoxGeometry(5, .17, 2.4), dark, vault, 0, -2.35, -.65)
        // Lathed cross-sections give machined bevels and stepped rebates real depth.
        const turned = (profile: number[][], material: InstanceType<typeof THREE.Material>, parent = vault, z = 0) => {
          const oriented = profile[0][0] === 0 || profile[1][1] < profile[0][1] ? profile : [...profile].reverse()
          const object = mesh(new THREE.LatheGeometry(oriented.map(([r, depth]) => new THREE.Vector2(r, depth)), 128), material, parent, 0, 0, z)
          object.rotation.x = Math.PI / 2; return object
        }
        turned([[1.6, -1.55], [1.6, -.12], [1.63, .04], [1.7, .08], [1.75, .18], [1.93, .18], [2.01, .1], [2.02, -.16], [1.94, -.22], [1.94, -1.55]], metal)
        turned([[1.71, .17], [1.73, .205], [1.77, .205], [1.79, .17]], bronze)
        turned([[1.89, .18], [1.9, .2], [1.93, .2], [1.95, .16]], titanium)
        turned([[1.59, -.12], [1.63, -.12], [1.63, -1.6], [1.59, -1.6]], dark)
        mesh(new THREE.CircleGeometry(1.6, 96), white, vault, 0, 0, -1.65)
        for (let i = 0; i < 16; i++) {
          const a = (i + .5) / 16 * Math.PI * 2
          const screw = mesh(new THREE.CylinderGeometry(.045, .045, .04, 6), dark, vault, Math.cos(a) * 1.84, Math.sin(a) * 1.84, .21)
          screw.rotation.x = Math.PI / 2
        }
        const hinge = new THREE.Group(); hinge.position.set(-1.94, 0, .18); vault.add(hinge)
        const door = new THREE.Group(); door.position.x = 1.94; hinge.add(door)
        turned([[0, -.55], [1.43, -.55], [1.5, -.49], [1.55, -.37], [1.57, .18], [1.54, .27], [1.47, .31], [0, .31]], metal, door)
        turned([[1.39, .31], [1.405, .335], [1.45, .335], [1.47, .31]], titanium, door)
        turned([[1.29, .312], [1.3, .319], [1.315, .319], [1.325, .312]], bronze, door)
        turned([[1.35, -.55], [1.39, -.6], [1.45, -.6], [1.47, -.55]], bronze, door)
        mesh(new THREE.CircleGeometry(1.34, 96), dark, door, 0, 0, -.56).rotation.y = Math.PI
        for (let i = 0; i < 8; i++) {
          const a = (i + .5) / 8 * Math.PI * 2
          const fastener = mesh(new THREE.CylinderGeometry(.034, .034, .018, 6), dark, door, Math.cos(a) * 1.43, Math.sin(a) * 1.43, .35)
          fastener.rotation.x = Math.PI / 2
        }
        mesh(new THREE.BoxGeometry(.78, .16, .025), bronze, door, 0, .86, .34)
        const plate = makeTexture(ctx => {
          ctx.fillStyle = '#705737'; ctx.fillRect(0, 0, 512, 512)
          ctx.fillStyle = '#dbccab'; ctx.textAlign = 'center'; ctx.font = 'bold 38px Georgia'; ctx.fillText('EVIDENCE ARCHIVE', 256, 257)
          ctx.font = '22px Georgia'; ctx.fillText('PRECISION • SECURITY • PERMANENCE', 256, 305)
        })
        plate.colorSpace = THREE.SRGBColorSpace
        mesh(new THREE.PlaneGeometry(.69, .12), new THREE.MeshStandardMaterial({ map: plate, roughness: .52, metalness: .45 }), door, 0, .86, .355)
        for (const x of [-.3, .3]) {
          const rivet = mesh(new THREE.SphereGeometry(.018, 12, 8), titanium, door, x * 1.17, .86, .362)
          rivet.scale.z = .4
        }
        // Fixed bearing housings and articulated door-side hinge straps.
        for (const y of [-.92, .92]) {
          mesh(new THREE.BoxGeometry(.6, .48, .19), dark, vault, -2.12, y, .12)
          mesh(new THREE.BoxGeometry(.7, .24, .14), metal, hinge, .26, y, .07)
          mesh(new THREE.CylinderGeometry(.15, .15, .63, 32), bronze, vault, -1.94, y, .18)
          mesh(new THREE.CylinderGeometry(.102, .102, .7, 32), titanium, hinge, 0, y, 0)
          for (const offset of [-.3, .3]) mesh(new THREE.CylinderGeometry(.17, .17, .08, 32), metal, vault, -1.94, y + offset, .18)
          for (const x of [-2.33, -2.03]) for (const dy of [-.15, .15]) {
            const pin = mesh(new THREE.CylinderGeometry(.035, .035, .03, 6), titanium, vault, x, y + dy, .23)
            pin.rotation.x = Math.PI / 2
          }
        }
        const lock = new THREE.Group(); door.add(lock); lock.position.set(-.04, -.03, .4)
        turned([[0, -.06], [.24, -.06], [.28, -.01], [.28, .06], [.22, .1], [0, .1]], bronze, lock)
        mesh(new THREE.TorusGeometry(.55, .047, 12, 96), titanium, lock, 0, 0, .2)
        for (let i = 0; i < 5; i++) {
          const a = i * Math.PI * 2 / 5
          const spoke = mesh(new THREE.CylinderGeometry(.026, .038, .45, 16), metal, lock, Math.sin(a) * .32, Math.cos(a) * .32, .18)
          spoke.rotation.z = -a; spoke.rotation.x = .1
        }
        const hub = mesh(new THREE.CylinderGeometry(.115, .14, .16, 48), titanium, lock, 0, 0, .21); hub.rotation.x = Math.PI / 2
        // Small separate combination dial, deliberately not clock-like concentric tick marks.
        const dial = mesh(new THREE.CylinderGeometry(.12, .14, .08, 48), bronze, door, .67, -.53, .38); dial.rotation.x = Math.PI / 2
        const bolts: { object: InstanceType<typeof THREE.Mesh>; angle: number }[] = []
        for (let i = 0; i < 8; i++) {
          const angle = (i + .5) * Math.PI / 4
          const bolt = mesh(new THREE.CylinderGeometry(.085, .085, .4, 24), titanium, door, Math.cos(angle) * 1.54, Math.sin(angle) * 1.54, -.16)
          bolt.rotation.z = angle - Math.PI / 2; bolts.push({ object: bolt, angle })
          const sleeve = mesh(new THREE.CylinderGeometry(.113, .113, .18, 24), dark, door, Math.cos(angle) * 1.37, Math.sin(angle) * 1.37, -.16)
          sleeve.rotation.z = angle - Math.PI / 2
        }
        scene.add(new THREE.AmbientLight(0xadb6c0, .12))
        const key = new THREE.DirectionalLight(0xe6e9ef, 3.2); key.position.set(-3, 5, 6); scene.add(key)
        key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -.0003; key.shadow.normalBias = .025
        key.shadow.camera.left = -6; key.shadow.camera.right = 6; key.shadow.camera.top = 6; key.shadow.camera.bottom = -4; key.shadow.radius = 3
        const rim = new THREE.DirectionalLight(0xb9c9db, 1.5); rim.position.set(5, 1, 2); scene.add(rim)
        const glow = new THREE.PointLight(0xffd49a, 0, 10, 2); glow.position.set(0, .5, -.7); scene.add(glow)
        const beamMaterial = new THREE.MeshBasicMaterial({ color: 0xffe5b7, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending })
        const beam = mesh(new THREE.ConeGeometry(2.2, 7, 48, 1, true), beamMaterial, vault, 0, 0, 2.5); beam.rotation.x = -Math.PI / 2
        const dustGeometry = new THREE.BufferGeometry()
        const dust = new Float32Array(150 * 3)
        for (let i = 0; i < 150; i++) { dust[i * 3] = Math.sin(i * 12.98) * 4; dust[i * 3 + 1] = Math.cos(i * 7.13) * 3; dust[i * 3 + 2] = Math.sin(i * 3.14) * 4 }
        dustGeometry.setAttribute('position', new THREE.BufferAttribute(dust, 3))
        const dustMaterial = new THREE.PointsMaterial({ color: 0xf1d4a0, size: .014, transparent: true, opacity: 0, depthWrite: false })
        const particles = new THREE.Points(dustGeometry, dustMaterial); scene.add(particles)
        const resize = () => { if (!canvas.current) return; const { clientWidth: w, clientHeight: h } = canvas.current; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix() }
        resize(); window.addEventListener('resize', resize)
        const ease = (a: number, b: number, t: number) => { const p = Math.max(0, Math.min(1, (t - a) / (b - a))); return p * p * (3 - 2 * p) }
        const contextLost = (event: Event) => { event.preventDefault(); renderer.setAnimationLoop(null); setFallback(true) }
        canvas.current.addEventListener('webglcontextlost', contextLost)
        renderer.setAnimationLoop(() => {
          const t = (performance.now() - start.current) / 1000
          const reveal = ease(.45, 1.7, t)
          vault.visible = t > .45
          key.intensity = reveal * 3.2; rim.intensity = reveal * 1.5
          lock.rotation.z = -ease(1.45, 2.7, t) * Math.PI * 1.15
          bolts.forEach(({ object, angle }, i) => {
            const radius = 1.54 - ease(2.35 + i * .075, 2.63 + i * .075, t) * .3
            object.position.x = Math.cos(angle) * radius; object.position.y = Math.sin(angle) * radius
          })
          const opened = ease(3, 4.9, t)
          hinge.rotation.y = -opened * Math.PI * .63
          glow.intensity = opened * 16
          white.opacity = opened * .95; white.emissiveIntensity = opened * 2
          beamMaterial.opacity = opened * .025
          dustMaterial.opacity = opened * .65
          particles.rotation.y = t * .035; particles.position.y = t * .017
          const mobile = camera.aspect < .8
          camera.position.set(4.8 - ease(1.1, 5.5, t) * .9, .7 - ease(1.1, 5.5, t) * .2, (mobile ? 13.2 : 8.2) - ease(1.1, 5.5, t) * .7)
          camera.lookAt(-.15, -.08, -.35)
          renderer.render(scene, camera)
        })
        cleanup = () => {
          renderer.setAnimationLoop(null); window.removeEventListener('resize', resize)
          canvas.current?.removeEventListener('webglcontextlost', contextLost)
          const materials = new Set<InstanceType<typeof THREE.Material>>()
          scene.traverse(object => { if (object instanceof THREE.Mesh || object instanceof THREE.Points) { object.geometry.dispose(); (Array.isArray(object.material) ? object.material : [object.material]).forEach(m => materials.add(m)) } })
          materials.forEach(m => m.dispose()); textures.forEach(texture => texture.dispose()); environment.dispose(); key.shadow.dispose(); renderer.dispose()
        }
      } catch { if (!disposed) setFallback(true) }
    }
    void setup()
    return () => { disposed = true; cleanup?.() }
  }, [lightweight])

  return <motion.div role="dialog" aria-modal="true" aria-label="Proof of Attempt cinematic introduction" onKeyDown={event => {
    if (event.key === 'Escape') complete.current()
    if (event.key === 'Tab') { event.preventDefault(); skip.current?.focus() }
  }} className="fixed inset-0 z-[100] overflow-hidden bg-[#080808] text-[#f0f0f0] print:hidden"
    initial={{ opacity: 1 }} animate={{ opacity: [1, 1, 0] }} transition={{ duration: 10.8, times: [0, .88, 1] }}>
    <span className="sr-only" role="status">{phases[phase]}</span>
    <motion.div className="absolute inset-x-5 top-6 z-20 flex items-center justify-between gap-3 sm:inset-x-10 sm:top-9" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: .45, duration: .8 }}>
      <div className="font-mono text-[12px] tracking-[.14em] text-[#c9b999]">POA <span className="hidden sm:inline">/ THE EVIDENCE ARCHIVE</span></div>
      <button ref={skip} onClick={() => complete.current()} className="flex min-h-11 items-center gap-4 rounded-md border border-[#bca27b]/40 bg-[#080808]/80 px-4 font-mono text-[12px] tracking-wider text-[#f0f0f0] transition hover:border-[#c6ff34] hover:text-[#c6ff34]">SKIP INTRO <span aria-hidden="true">↗</span></button>
    </motion.div>
    <motion.div className="absolute inset-0" animate={{ opacity: [0, 1, 1, 0] }} transition={{ duration: 6.8, times: [0, .22, .79, 1] }}>
      {!fallback && <canvas ref={canvas} aria-hidden="true" className="h-full w-full" />}
      {fallback && <div aria-hidden="true" className="intro-fallback"><div className="intro-fallback-interior" /><div className="intro-fallback-door"><div className="intro-fallback-wheel"><svg viewBox="0 0 100 100" fill="none"><circle cx="50" cy="50" r="44" stroke="#b6aa95" strokeWidth="5" /><circle cx="50" cy="50" r="11" fill="#776449" stroke="#b6aa95" strokeWidth="3" />{[0, 120, 240].map(a => <path key={a} d="M50 39V7" stroke="#b6aa95" strokeWidth="6" transform={`rotate(${a} 50 50)`} />)}</svg></div><div className="intro-vault-plate">EVIDENCE ARCHIVE</div>{Array.from({ length: 8 }, (_, i) => <div className="intro-bolt-track" key={i} style={{ transform: `rotate(${i * 45 + 22.5}deg)` }}><i style={{ animationDelay: `${2.35 + i * .075}s` }} /></div>)}</div></div>}
    </motion.div>
    <div aria-hidden="true" className="intro-film-grain pointer-events-none absolute inset-0" />
    <motion.div aria-hidden="true" className="pointer-events-none absolute inset-0 flex items-center justify-center" style={{ perspective: 1000 }}
      initial={{ opacity: 0 }} animate={{ opacity: [0, 0, 1, 1, 0] }} transition={{ duration: 10.1, times: [0, .43, .49, .86, 1] }}>
      <motion.article className="intro-letter relative w-[min(84vw,410px)] origin-center px-6 py-6 text-[#25212A] sm:px-8 sm:py-8"
        initial={{ scale: .12, y: 25, rotateY: -45, rotateX: 15, rotateZ: -9 }}
        animate={{ scale: [.12, .92, 1, 1.04, 7], y: [25, 0, -4, -7, 0], rotateY: [-45, -5, 0, 0, 0], rotateX: [15, 2, 0, 0, 0], rotateZ: [-9, -3, -1, 0, 0], backgroundColor: ['#C5B8C9', '#C5B8C9', '#C5B8C9', '#C5B8C9', '#080808'] }}
        transition={{ delay: 4.55, duration: 5.35, times: [0, .23, .43, .7, 1], ease: [.25, .1, .25, 1] }}>
        <motion.div className="relative z-10" animate={{ opacity: [1, 1, 0], filter: ['blur(0px)', 'blur(0px)', 'blur(3px)'] }} transition={{ delay: 7.6, duration: 1.9, times: [0, .4, 1] }}>
          <div className="flex items-start justify-between gap-3 border-b border-[#A99EAA] pb-4"><div><p className="text-[12px] tracking-[.12em]">THE EVIDENCE ARCHIVE</p><h2 className="mt-2 text-xl font-bold tracking-tight">PROOF OF ATTEMPT</h2></div><svg width="32" height="38" viewBox="0 0 36 40" fill="none"><path d="M7 34V5h16l8 8v12H16v9H7Z" stroke="#594263" strokeWidth="1.5" /><path d="m12 20 5 5 12-13M23 5v9h8" stroke="#594263" strokeWidth="1.5" /><path d="m12 20 5 5 12-13" stroke="#C6FF34" strokeWidth="1.5" /></svg></div>
          <p className="mt-5 text-center text-sm font-bold tracking-[.12em]">DIGITAL EVIDENCE RECORD</p>
          <p className="mt-2 text-center text-[12px] tracking-wide text-[#594263]">ILLUSTRATIVE SPECIMEN · NOT A REAL RECEIPT</p>
          <dl className="mt-5 space-y-3 text-sm leading-5">
            <div><dt className="inline">Receipt ID: </dt><dd className="inline">POA-2026-XXXXX</dd></div>
            <div><dt className="inline">Portal: </dt><dd className="inline">UPSC</dd></div>
            <div><dt className="inline">Incident: </dt><dd className="inline">Application Submission Failure</dd></div>
            <div><dt className="inline">Incident Date: </dt><dd className="inline">29 November 2026</dd></div>
            <div><dt className="inline">Evidence Status: </dt><dd className="inline border-b border-[#A99EAA] font-bold">PRESERVED*</dd></div>
          </dl>
        </motion.div>
        <motion.div className="relative z-10 mt-5 border-t border-[#A99EAA] pt-4" initial={{ rotateX: -95, opacity: 0 }} animate={{ rotateX: 0, opacity: 1 }} transition={{ delay: 5.5, duration: 1, ease: [.2, .7, .2, 1] }} style={{ transformOrigin: 'top', transformStyle: 'preserve-3d' }}>
          <p className="text-[12px] tracking-wide">CRYPTOGRAPHIC FINGERPRINT / SHA-256</p>
          <div className="relative mt-2 h-10">
            <motion.p className="absolute inset-0 break-all text-sm leading-5" animate={{ opacity: [1, 1, 0] }} transition={{ delay: 7.5, duration: 1.1, times: [0, .4, 1] }}>7e3b 9a02 · · · d81c 4f60<br />[ stylised specimen fingerprint ]</motion.p>
            <motion.p className="absolute inset-0 break-all font-mono text-sm leading-5 text-[#594263]" initial={{ opacity: 0 }} animate={{ opacity: [0, 1, 0] }} transition={{ delay: 7.85, duration: 1.45, times: [0, .4, 1] }}>01110000 01110010 01101111<br />SHA256::EVIDENCE::PRESERVE</motion.p>
          </div>
          <div className="mt-4 flex items-end justify-between gap-3"><span className="intro-handwritten text-xl text-[#594263]">Let the record remain.</span><span className="intro-specimen-stamp">SPECIMEN</span></div>
          <p className="mt-4 text-[12px] leading-4 text-[#594263]">*Visual storytelling only. No evidence has been submitted, verified or preserved.</p>
        </motion.div>
        <motion.div className="pointer-events-none absolute inset-0 border border-[#9747ff]" initial={{ opacity: 0 }} animate={{ opacity: [0, .8, 0], boxShadow: ['0 0 0px #9747ff00', '0 0 35px #9747ff66', '0 0 0px #9747ff00'] }} transition={{ delay: 8, duration: 1.5, times: [0, .4, 1] }} />
      </motion.article>
    </motion.div>
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 flex items-center justify-center">{Array.from({ length: lightweight ? 28 : 70 }, (_, i) => <motion.span key={i} className={`absolute ${i % 3 ? 'h-px w-2' : 'size-1'} ${i % 7 === 0 ? 'bg-[#c6ff34]' : i % 3 ? 'bg-[#e8d9ba]' : 'bg-[#9747ff]'}`} initial={{ opacity: 0 }} animate={{ opacity: [0, .75, .5, 0], x: [Math.sin(i * 2.4) * 160, Math.sin(i * 2.4) * 230, Math.sin(i * 2.4) * 650], y: [Math.cos(i * 2.4) * 220, Math.cos(i * 2.4) * 280, Math.cos(i * 2.4) * 500], rotate: [i * 17, i * 17 + 90], scale: [1, .6, 0] }} transition={{ delay: 8.3 + i % 5 * .08, duration: 1.9, ease: 'easeOut' }} />)}</div>
    <motion.div aria-hidden="true" className="absolute inset-x-6 bottom-7 sm:inset-x-12 sm:bottom-9" animate={{ opacity: [0, 1, 1, 0] }} transition={{ duration: 10.8, times: [0, .12, .79, 1] }}><div className="mx-auto max-w-[580px]"><div className="mb-3 flex items-center justify-between gap-4 font-mono text-[12px] tracking-[.06em]"><span className="text-[#d6c4a3]">{phases[phase]}</span><span className="text-[#999]">{Math.floor(progress).toString().padStart(2, '0')}%</span></div><div className="h-px bg-[#a6a6a6]/20"><div className="h-px bg-[#bca27b] transition-[width] duration-100" style={{ width: `${progress}%` }} /></div></div></motion.div>
  </motion.div>
}

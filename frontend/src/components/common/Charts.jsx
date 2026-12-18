// Operational charts (doc 16 §6 "Sparkline / bar": only real operational counts, no fictional metrics;
// draw once, numbers never count up; values are also available as text).
import { useId } from 'react'

/* Area + line on the forest focus panel (A-01-web hero chart). Time axis always left→right. */
export function FocusAreaChart({ points, height = 190, label }) {
  const gid = useId().replace(/:/g, '')
  const w = 1000
  const max = Math.max(1, ...points.map(p => p.value))
  const pad = 18
  const n = points.length
  const x = i => (n === 1 ? w / 2 : (i / (n - 1)) * w)
  const y = v => height - pad - (v / max) * (height - pad * 2)
  const line = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')
  const area = `${line} L${w},${height} L0,${height} Z`
  const showDots = n <= 14
  const tickEvery = n > 14 ? Math.ceil(n / 7) : 1
  return (
    <figure dir="ltr" style={{ margin: '6px -22px -22px' }}>
      <svg viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none" width="100%" height={height} role="img" aria-label={label}>
        <defs>
          <linearGradient id={'g' + gid} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#8DB9A8" stopOpacity=".34" />
            <stop offset="100%" stopColor="#8DB9A8" stopOpacity=".06" />
          </linearGradient>
        </defs>
        {[0.25, 0.5, 0.75].map(f => (
          <line key={f} x1="0" x2={w} y1={height * f} y2={height * f} stroke="rgba(244,240,232,.08)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
        ))}
        <path d={area} fill={`url(#g${gid})`} />
        <path d={line} fill="none" stroke="#B8D5C9" strokeWidth="2.5" vectorEffect="non-scaling-stroke" strokeLinejoin="round" className="chart-draw" />
        {showDots && points.map((p, i) => (
          <circle key={i} cx={x(i)} cy={y(p.value)} r="4" fill="#B8D5C9" vectorEffect="non-scaling-stroke" />
        ))}
      </svg>
      <figcaption style={{ display: 'flex', padding: '0 0 12px', background: 'rgba(11,31,27,.25)' }}>
        {points.map((p, i) => (
          <span key={i} style={{ flex: 1, textAlign: 'center', font: '400 11.5px var(--font-body)', color: 'var(--text-on-dark-tertiary)', paddingTop: 8, visibility: i % tickEvery === 0 ? 'visible' : 'hidden' }}>
            {p.label}
          </span>
        ))}
      </figcaption>
    </figure>
  )
}

/* Stacked distribution bar + legend rows with count and share (A-01-web "By status"). */
export function Distribution({ rows, total }) {
  const sum = total ?? rows.reduce((a, r) => a + r.value, 0)
  return (
    <div style={{ display: 'grid', gap: 10 }}>
      <div className="dist-bar" aria-hidden="true">
        {sum === 0
          ? <div style={{ flex: 1, background: 'var(--limestone-200)' }} />
          : rows.filter(r => r.value > 0).map(r => (
            <div key={r.label} style={{ flex: r.value, background: r.ring ? 'transparent' : r.color, boxShadow: r.ring ? `inset 0 0 0 2px ${r.color}` : 'none' }} />
          ))}
      </div>
      <div role="table" aria-label="Distribution">
        {rows.map(r => (
          <div key={r.label} className="dist-row" role="row">
            <span className="sw" style={r.ring ? { boxShadow: `inset 0 0 0 2px ${r.color}` } : { background: r.color }} aria-hidden="true" />
            <span role="cell">{r.label}</span>
            <span role="cell" className="n">{r.value}</span>
            <span role="cell" className="p">{sum ? Math.round((r.value / sum) * 100) : 0}%</span>
          </div>
        ))}
      </div>
    </div>
  )
}

/* Horizontal bars with mono keys (A-01-web "By channel"). */
export function HBars({ rows }) {
  const max = Math.max(1, ...rows.map(r => r.value))
  return (
    <div role="table" aria-label="Breakdown">
      {rows.map(r => (
        <div key={r.label} className="hbar" role="row">
          <span className="k" role="cell">{r.label}</span>
          <span className="track" aria-hidden="true"><span className="fill" style={{ display: 'block', width: `${(r.value / max) * 100}%`, background: r.value ? 'var(--forest-700)' : 'transparent' }} /></span>
          <span className="n" role="cell">{r.value}</span>
        </div>
      ))}
    </div>
  )
}

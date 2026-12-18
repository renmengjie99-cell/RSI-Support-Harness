import { useId } from 'react'
export function Mark({ size = 30 }: { size?: number }) {
  return (
    <svg viewBox="0 0 36 36" width={size} height={size} className="mark" aria-hidden>
      <rect width="36" height="36" rx="10" fill="#191b19" />
      <path d="M8 12h3V9h14v3h3v12h-4v4h-3v-4H8Z" fill="#cdff87" />
      <path fill="#191b19" d="M12 15h3v5h-3zm9 0h3v5h-3z" />
    </svg>
  )
}
const colors = [
  ['#e3eaff', '#94aff6', '#40518d'],
  ['#fbebd4', '#ffb96f', '#8d4a38'],
  ['#d9f1e8', '#7bc9ad', '#396755'],
  ['#eee6fb', '#b99beb', '#675482'],
  ['#ffe4e5', '#f19399', '#99526d'],
  ['#e3edf5', '#89b9d1', '#396786'],
  ['#fff0c1', '#f5cc50', '#89522f'],
  ['#e6efd6', '#aacc81', '#47754c'],
  ['#e7e7e4', '#717877', '#292e2e'],
]
export function Avatar({ n, size = 34 }: { n: number; size?: number }) {
  const [bg, body, hair] = colors[n % colors.length],
    f = n % 9
  const top = [
    'M2 10V5H4V3H6V5H8V7H12V5H14V3H16V5H18V11Z',
    'M4 10V5H7V2H9V5H11V3H14V6H16V11Z',
    'M4 10V5H5V1H8V4H9V8H12V3H13V1H16V8H17V12Z',
    'M1 11V7H3V5H7V4H14V6H17V8H19V13Z',
    'M3 10V5H6V7H9V4H11V2H15V4H13V6H17V10Z',
    'M3 10V4H6V5H8V7H13V4H17V10Z',
    'M2 11V6H5V4H8V7H13V4H16V6H19V11Z',
    'M5 9V6H7V4H11V2H15V4H13V6H15V9Z',
    'M2 10V7H4V5H6V3H14V5H17V7H18V11Z',
  ][f]
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      className="avatar"
      shapeRendering="crispEdges"
      aria-hidden
    >
      <path fill={bg} d="M0 0H20V20H0Z" />
      <path fill={f === 8 || f === 3 ? hair : body} d={top} />
      <path fill={body} d="M4 9V7H16V9H18V17H16V19H4V17H2V9Z" />
      <path fill={hair} opacity=".35" d="M2 14H4V16H6V17H16V19H4V17H2ZM4 18H16V20H4Z" />
      {f === 0 && <path fill={hair} opacity=".6" d="M4 6H6V9H4ZM14 6H16V9H14ZM9 7H11V10H9Z" />}
      {f === 2 && <path fill="#fff" d="M6 3H7V7H6ZM14 3H15V7H14Z" />}
      {f === 8 && <path fill="#ffe0c1" d="M4 10H16V17H14V19H6V17H4Z" />}
      <path
        d={
          f === 3 || f === 8
            ? 'M3 10H17V13H16V14H12V13H11V11H9V13H8V14H4V13H3Z'
            : 'M6 11H8V14H6ZM12 11H14V14H12Z'
        }
        fill="#262729"
      />
      {f === 6 ? (
        <path fill="#cf7125" d="M8 13H12V15H8Z" />
      ) : (
        <path fill="#333" d={f % 2 ? 'M9 15H11V16H9Z' : 'M8 15H9V16H11V15H12V16H11V17H9V16H8Z'} />
      )}
      <path fill="#f79a8c" opacity=".85" d="M4 14H6V15H4ZM14 14H16V15H14Z" />
    </svg>
  )
}
export function ProductArt({ size = 50 }: { size?: number }) {
  const id = useId().replaceAll(':', ''),
    g = (s: string) => 'url(#' + id + s + ')'
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" className="product" aria-hidden>
      <defs>
        <linearGradient id={id + 'band'} x2=".85" y2=".3">
          <stop stopColor="#15171b" />
          <stop offset=".14" stopColor="#71767d" />
          <stop offset=".48" stopColor="#23252b" />
          <stop offset="1" stopColor="#090b0f" />
        </linearGradient>
        <linearGradient id={id + 'cup'} x2="1" y2=".6">
          <stop stopColor="#3e4045" />
          <stop offset=".35" stopColor="#07080b" />
          <stop offset=".7" stopColor="#464a51" />
          <stop offset=".84" stopColor="#212327" />
          <stop offset="1" stopColor="#050505" />
        </linearGradient>
        <radialGradient id={id + 'face'} cx=".28" cy=".18" r=".9">
          <stop stopColor="#565960" />
          <stop offset=".52" stopColor="#2e3137" />
          <stop offset="1" stopColor="#101114" />
        </radialGradient>
        <radialGradient id={id + 'shade'}>
          <stop stopColor="#222" stopOpacity=".25" />
          <stop offset="1" stopColor="#222" stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect fill="#f0f0ef" width="100" height="100" rx="16" />
      <ellipse fill={g('shade')} cx="51" cy="88" rx="40" ry="6" />
      <g transform="rotate(-17,50,52)">
        <path d="M18 57C12-1 88-6 83 57" fill="none" stroke="#080809" strokeWidth="10" />
        <path
          d="M18 48C15-2 86-5 83 50"
          fill="none"
          stroke={g('band')}
          strokeWidth="10"
          strokeLinecap="round"
        />
        <path d="M14 45Q12 14 43 8" fill="none" stroke="#999" strokeWidth=".8" />
        <g transform="rotate(-13,28,64)">
          <rect x="12" y="44" width="26" height="39" rx="13" fill={g('cup')} />
          <ellipse cx="33" cy="63" rx="11" ry="20" fill={g('face')} />
          <ellipse cx="34" cy="63" rx="6" ry="13" fill="#0b0c0d" />
        </g>
        <g transform="rotate(22,66,67)">
          <rect x="44" y="47" width="32" height="43" rx="15" fill={g('cup')} />
          <rect x="57" y="46" width="32" height="43" rx="15" fill={g('band')} />
          <rect
            x="63"
            y="48"
            width="26"
            height="39"
            rx="13"
            fill={g('face')}
            stroke="#535659"
            strokeWidth=".7"
          />
          <rect x="71" y="39" width="9" height="19" rx="4" fill={g('band')} />
          <circle cx="76" cy="67" r="4" stroke="#73767a" fill="none" />
          <rect x="63" y="81" width="3" height="1.5" rx=".6" fill="#9dd691" />
        </g>
      </g>
    </svg>
  )
}

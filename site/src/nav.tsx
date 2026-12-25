import type { MouseEvent, ReactNode } from 'react'
import { useEffect, useState } from 'react'
import { matchRoute, type Match } from './lib/router.ts'

/** Same-origin navigation without a reload. The hash after the path is kept for in-page anchors. */
export function go(path: string) {
  const url = new URL(path, window.location.origin)
  window.history.pushState({}, '', url.pathname + url.hash)
  window.dispatchEvent(new PopStateEvent('popstate'))
  if (url.hash) document.getElementById(url.hash.slice(1))?.scrollIntoView()
  else window.scrollTo(0, 0)
}

export function link(path: string, label: ReactNode, className?: string, current?: boolean) {
  const click = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return
    event.preventDefault()
    go(path)
  }
  return <a href={path} onClick={click} className={className} aria-current={current ? 'page' : undefined}>{label}</a>
}

export function usePath(): Match {
  const [path, setPath] = useState(() => matchRoute(window.location.pathname))
  useEffect(() => {
    const onPop = () => setPath(matchRoute(window.location.pathname))
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])
  return path
}

/** The subset of the published schema 2 (lib/types.ts on the route-comparison branch) that the reference route page reads. */
import type { Group } from '../components/ui.tsx'

export interface Spread { median: number | null; p25: number | null; p75: number | null }

export interface CellData {
  flights: number
  days: number
  aircraft: number
  compared: boolean
  g_per_pkm: Spread
  method_band_pct: number | null
  pct_partial_legs: number | null
  fills: Record<string, number>
  load_layers: Record<string, number>
  seat_basis: Record<string, number>
  ocean_gap_share_pct?: { median: number | null; p95: number | null }
}
export interface TypeCellData extends CellData { type: string; name: string | null; group: Group | null; vs_route_pct: number | null; not_compared_reason: string | null }
export interface OperatorCellData extends CellData { operator: string; name: string | null; group: Group | null; vs_route_pct: number | null; not_compared_reason: string | null }

export interface AirportData { icao: string; iata: string | null; name: string; city: string | null; country: string }
export interface DirectionData { origin: string; dest: string; route: CellData; types: TypeCellData[]; operators: OperatorCellData[] }
export interface RouteData { route_key: string; distance_km: number | null; band: string | null; airports: Record<string, AirportData>; directions: DirectionData[] }
export interface KindData { code: string; title: string; text: string; window_pct: number }

export interface WindowData { end: string; days: number; rules: { min_flights: number; min_days: number; min_aircraft: number }; group_threshold_pct: number }

export interface SampleData { window: WindowData; kinds: KindData[]; routes: Record<string, RouteData> }

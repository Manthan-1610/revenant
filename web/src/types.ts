// Mirrors the Pydantic `Graveyard` model in revenant/api/graveyard.py (served at /api/graveyard).

export interface TombstoneView {
  name: string;
  died: string;
  hosts: string[];
  donor_symbols: string[];
  donor_cover: string[];
}

export interface ExhumeView {
  captures: number;
  hosts: number;
  by_kind: Record<string, number>;
  per_host: Record<string, number>;
  oldest: string;
  newest: string;
}

export interface AutopsyView {
  documented_parameters: number;
  quirks: string[];
}

export interface ReanimateView {
  kiro_version: string;
  build_seconds: number;
  checks_passed: number;
  checks_total: number;
  check_names: string[];
}

export interface PropertyView {
  id: string;
  title: string;
  status: string;
}

export interface BeatView {
  property: string;
  status_code: number | null;
  ms: number;
}

export interface PulseView {
  overall: string;
  gaps: string[];
  properties: PropertyView[];
  replay_text: string;
  beats: BeatView[];
}

export interface VictimLogView {
  status: string | null;
  call: string | null;
  library: string | null;
  library_unmodified: boolean | null;
  rows: number | null;
  sample: Record<string, Record<string, string>> | null;
  error: string | null;
  ran_at_utc: string | null;
}

export interface HauntView {
  status: string;
  dead: VictimLogView;
  alive: VictimLogView;
}

export interface DonorRange {
  first_date: string;
  last_date: string;
}

export interface Graveyard {
  tombstone: TombstoneView;
  exhume: ExhumeView;
  autopsy: AutopsyView;
  reanimate: ReanimateView;
  pulse: PulseView;
  haunt: HauntView;
  donors: Record<string, DonorRange>;
}

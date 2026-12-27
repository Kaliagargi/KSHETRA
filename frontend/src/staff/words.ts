export const FINDINGS: Record<string, string> = {
  upward_curl: 'Upward curl', downward_curl: 'Downward curl', puckering: 'Puckering or crinkling', vein_thickening: 'Thickened veins',
  yellowing: 'Yellowing', scarring: 'Scarring or silvering', insects_visible: 'Insects visible', webbing: 'Webbing', stunting: 'Stunted growth',
  leaf_spots: 'Leaf spots', looks_healthy: 'Looks healthy', photo_not_usable: 'Photos not usable',
};
export const CAUSES: Record<string, string> = {
  thrips: 'Thrips', mites: 'Mites', suspected_virus: 'Suspected virus', other: 'Other explanation', unresolved: 'Unresolved',
};
export const BASES: Record<string, string> = { photo_review: 'Photos only', field_inspection: 'Field inspection', documented_test: 'Documented test' };
const REASONS: Record<string, string> = {
  not_taken: 'not taken', poor_quality: 'poor quality', farmer_unsure: 'grower does not know', not_answered: 'not answered', no_permission: 'no permission',
  not_given: 'not given', no_boundary: 'field not marked', switched_off: 'service switched off', not_ready: 'not in yet', service_failed: 'service did not answer',
  too_few_days: 'too few days of data', plot_too_small: 'plot too small for a 10 m picture', no_recent_clear_picture: 'no clear picture in the last 15 days',
  cannot_reach: 'grower not in the field', camera_problem: 'camera problem', plant_gone: 'plant is gone', no_time: 'no time', other: 'other reason',
};
export const plain = (s: string) => s.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());
export const reason = (s: string) => REASONS[s] ?? plain(s).toLowerCase();
export const STATUS: Record<string, string> = {
  draft: 'Draft', submitted: 'Waiting for review', needs_evidence: 'Waiting for the grower', assessed: 'Assessed', unresolved: 'Unresolved',
};
const ERRORS: Record<string, string> = {
  offline: 'No connection. Nothing was saved.', login_not_recognised: 'That login and password do not match.', too_many_attempts: 'Too many tries. Wait 15 minutes.',
  unresolved_stands_alone: '“Unresolved” cannot be combined with a cause.', referral_reason_needed: 'Say why an inspection is needed.',
  not_possible_now: 'The case has moved on. Reload to see its current state.', case_not_found: 'This case is not available to you.',
  export_has_withdrawn_cases: 'A case in this export has since been withdrawn. Make a new export instead.', no_review: 'There is no review yet.',
  practice_and_real_do_not_mix: 'Practice accounts only get practice cases.',
};
export const problem = (e: unknown) => ERRORS[(e as { code?: string })?.code ?? ''] ?? 'That did not work. Please try again.';
export const when = (s: string) => new Date(s).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' });
export const day = (s: string) => new Date(s).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' });

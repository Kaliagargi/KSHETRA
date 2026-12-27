// Must match backend/app/vocab.py.
export type View = 'whole_plant' | 'leaf_top' | 'leaf_under';
export const VIEWS: View[] = ['whole_plant', 'leaf_top', 'leaf_under'];

export const OPTIONS = {
  onset: ['under_3_days', '3_to_7_days', '1_to_2_weeks', 'over_2_weeks'],
  affected_parts: ['new_leaves', 'old_leaves', 'flowers', 'fruit', 'whole_plant'],
  spread: ['one_plant', 'few_plants', 'patches', 'most_field'],
  prior_actions: ['sprayed', 'fertiliser', 'removed_plants', 'changed_watering', 'nothing'],
  plan_next: ['spray', 'wait', 'ask_someone', 'remove_plants'],
  purchase_intent: ['yes', 'no'],
  underside_signs: ['tiny_insects', 'scratches', 'webbing', 'nothing_seen'],
  curl_direction: ['up', 'down', 'both'],
  spray_count: ['one', 'two', 'three_plus'],
  changing: ['spreading', 'same', 'improving'],
} as const;
export type Field = keyof typeof OPTIONS;

export const MULTI: Field[] = ['affected_parts', 'prior_actions', 'underside_signs'];
export const ALONE = ['nothing', 'nothing_seen'];
export const STORY: Field[] = ['onset', 'affected_parts', 'spread', 'prior_actions'];
export const PLAN: Field[] = ['plan_next', 'purchase_intent'];
export const EXTRA: Field[] = ['underside_signs', 'curl_direction', 'spray_count', 'changing'];
export const SKIP_REASONS = ['cannot_reach', 'camera_problem', 'plant_gone', 'no_time', 'other'] as const;
export const CONSENTS = ['case_handling', 'follow_up', 'field_data', 'training', 'display', 'external_processing'] as const;
export type Consent = (typeof CONSENTS)[number];

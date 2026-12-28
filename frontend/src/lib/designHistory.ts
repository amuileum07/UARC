import type { RocketDesign } from "./types";

export interface Snapshot {
  design: RocketDesign;
  selection: string;
}

export interface DesignHistory {
  present: Snapshot;
  past: Snapshot[];
  future: Snapshot[];
  /** The design last saved or opened from storage; anything else is unsaved. */
  saved: RocketDesign;
  /** The text field being typed into; its keystrokes form one undo step. */
  typing: string | null;
}

type Update = (design: RocketDesign) => RocketDesign;

export type HistoryAction =
  | { type: "change"; update: Update; typing?: string }
  | { type: "automatic"; update: Update }
  | { type: "open"; design: RocketDesign; saved?: RocketDesign }
  | { type: "saved"; design: RocketDesign }
  | { type: "select"; selection: string }
  | { type: "seal" }
  | { type: "undo" }
  | { type: "redo" };

const LIMIT = 100;

export function startHistory(
  design: RocketDesign,
  selection: string,
): DesignHistory {
  return {
    present: { design, selection },
    past: [],
    future: [],
    saved: design,
    typing: null,
  };
}

function change(
  state: DesignHistory,
  { update, typing }: Extract<HistoryAction, { type: "change" }>,
): DesignHistory {
  const { present } = state;
  const design = update(present.design);
  if (design === present.design) return state;
  const continues = !!typing && typing === state.typing;
  return {
    ...state,
    present: { ...present, design },
    past: continues ? state.past : [...state.past, present].slice(-LIMIT),
    future: [],
    typing: typing ?? null,
  };
}

/** Terrain and weather arrive on their own schedule. They fill in every
 * matching snapshot instead of adding a step, so undo never drops them. */
function automatic(state: DesignHistory, update: Update): DesignHistory {
  type Environment = RocketDesign["environment"];
  // Shared references stay shared, so undo does not reload maps or mark a
  // saved design as edited.
  const environments = new Map<Environment, Environment>();
  const designs = new Map<RocketDesign, RocketDesign>();
  const apply = (design: RocketDesign): RocketDesign => {
    const known = designs.get(design);
    if (known) return known;
    const old = design.environment;
    const environment = environments.get(old) ?? update(design).environment;
    environments.set(old, environment);
    const next = environment === old ? design : { ...design, environment };
    designs.set(design, next);
    return next;
  };
  const snapshot = (item: Snapshot): Snapshot => {
    const design = apply(item.design);
    return design === item.design ? item : { ...item, design };
  };
  return {
    ...state,
    present: snapshot(state.present),
    past: state.past.map(snapshot),
    future: state.future.map(snapshot),
    saved: apply(state.saved),
  };
}

function travel(state: DesignHistory, back: boolean): DesignHistory {
  const target = back ? state.past.at(-1) : state.future[0];
  if (!target) return state;
  return {
    ...state,
    present: target,
    past: back ? state.past.slice(0, -1) : [...state.past, state.present],
    future: back ? [state.present, ...state.future] : state.future.slice(1),
    typing: null,
  };
}

export function designHistory(
  state: DesignHistory,
  action: HistoryAction,
): DesignHistory {
  switch (action.type) {
    case "change":
      return change(state, action);
    case "automatic":
      return automatic(state, action.update);
    case "open":
      return {
        ...change(state, { type: "change", update: () => action.design }),
        saved: action.saved ?? state.saved,
      };
    case "saved":
      return { ...state, saved: action.design, typing: null };
    case "select":
      return state.present.selection === action.selection
        ? state
        : {
            ...state,
            present: { ...state.present, selection: action.selection },
          };
    case "seal":
      return state.typing ? { ...state, typing: null } : state;
    case "undo":
      return travel(state, true);
    case "redo":
      return travel(state, false);
  }
}

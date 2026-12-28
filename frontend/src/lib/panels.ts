import { t } from "./i18n.ts";
import type { AddPanelOptions, DockviewApi } from "dockview-react";

export const panelTitles = {
  explorer: "프로젝트",
  properties: "속성",
  rocket: "로켓 설계",
  environment: "발사 환경",
  map: "지형 · 궤적",
  jobs: "작업 · 문제",
  results: "비행 결과",
  json: "설계 JSON",
};
export type PanelId = keyof typeof panelTitles;

const center: PanelId[] = ["rocket", "map", "results", "json"];
const sides: {
  ids: PanelId[];
  direction: "left" | "right" | "below";
  size: Pick<AddPanelOptions, "initialWidth" | "initialHeight">;
}[] = [
  { ids: ["explorer"], direction: "left", size: { initialWidth: 230 } },
  {
    ids: ["properties", "environment"],
    direction: "right",
    size: { initialWidth: 285 },
  },
  { ids: ["jobs"], direction: "below", size: { initialHeight: 180 } },
];
const opposite = { left: "right", right: "left", below: "above" } as const;

/** Where a missing panel belongs, given the panels that are still open. */
export function panelPlacement(
  id: PanelId,
  isOpen: (id: PanelId) => boolean,
): Pick<AddPanelOptions, "position" | "initialWidth" | "initialHeight"> {
  const side = sides.find(({ ids }) => ids.includes(id));
  const neighbour = (side?.ids ?? center).find(isOpen);
  if (neighbour) return { position: { referencePanel: neighbour } };
  if (side) {
    const main = center.find(isOpen);
    return {
      ...side.size,
      position: main
        ? { referencePanel: main, direction: side.direction }
        : { direction: side.direction },
    };
  }
  // Every central panel was closed: rebuild the centre beside a side group.
  for (const { ids, direction } of sides) {
    const edge = ids.find(isOpen);
    if (edge)
      return {
        position: { referencePanel: edge, direction: opposite[direction] },
      };
  }
  return {};
}

/** Return the open panel, or put it back in its usual place. */
export function ensurePanel(api: DockviewApi, id: PanelId) {
  return (
    api.getPanel(id) ||
    api.addPanel({
      id,
      component: id,
      title: t(panelTitles[id]),
      ...panelPlacement(id, (other) => !!api.getPanel(other)),
    })
  );
}

/** Restored layouts keep the titles of the language they were saved in. */
export function titlePanels(api: DockviewApi) {
  for (const id of Object.keys(panelTitles) as PanelId[])
    api.getPanel(id)?.api.setTitle(t(panelTitles[id]));
}

export function defaultLayout(api: DockviewApi) {
  api.clear();
  for (const id of [
    ...center,
    "explorer",
    "properties",
    "environment",
    "jobs",
  ] as const)
    ensurePanel(api, id);
  api.getPanel("rocket")?.api.setActive();
  api.getPanel("properties")?.api.setActive();
}

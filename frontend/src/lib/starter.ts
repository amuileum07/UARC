import { desktopApi } from "./bridge.ts";
import { t } from "./i18n.ts";
import type { RocketDesign } from "./types";

/** A design without parts or a motor, named in the user's language. */
export async function newDesign(): Promise<RocketDesign> {
  const design = await (await desktopApi()).get_new_design();
  const materials = Object.entries(design.materials ?? {}).map(
    ([id, material]) => [id, { ...material, name: t("사용자 재질") }],
  );
  return {
    ...design,
    name: t("새 로켓"),
    materials: Object.fromEntries(materials),
  };
}

export const exampleDesign = async () =>
  (await desktopApi()).get_example_design();

export const startingDesign = async () =>
  (await (await desktopApi()).get_initial_design()) ?? newDesign();

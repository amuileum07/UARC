import type { IDockviewPanelProps } from "dockview-react";
import { lazy, Suspense, useEffect } from "react";
import { preload } from "react-dom";
import { t, useLanguage } from "../../lib/i18n";
import { awsTileUrl, streamsAwsTerrain } from "../../lib/terrain";
import { useEnvironment, useSimulation } from "../../workspaceContexts";

const TerrainMap = lazy(() =>
  import("./TerrainMap").then((module) => ({ default: module.TerrainMap })),
);

function preloadOverview() {
  // Match the provider's cross-origin fetch so it can reuse this response.
  preload(awsTileUrl("0/0/0"), { as: "fetch", crossOrigin: "anonymous" });
}

export function MapPanel({ api }: IDockviewPanelProps) {
  // Map labels live in the Cesium scene; rebuild it in the new language.
  const language = useLanguage();
  const { environment, mapMode, terrainSource } = useEnvironment();
  const { result } = useSimulation();
  const site = mapMode === "result" ? result?.design.environment : environment;
  useEffect(() => {
    if (
      !site ||
      !streamsAwsTerrain(site.terrain, terrainSource) ||
      site.terrain?.heights.some((row) => row.includes(null))
    )
      return;
    // Dockview can mount a hidden tab and finish importing Cesium before
    // the first visit. Wait for visibility even when Suspense has resolved.
    if (api.isVisible) {
      preloadOverview();
      return;
    }
    const subscription = api.onDidVisibilityChange(({ isVisible }) => {
      if (isVisible) {
        subscription.dispose();
        preloadOverview();
      }
    });
    return () => subscription.dispose();
  }, [api, site, terrainSource]);

  return (
    <Suspense
      fallback={<p className="empty">{t("지도 엔진을 불러오는 중…")}</p>}
    >
      <TerrainMap key={language} />
    </Suspense>
  );
}

import type { AppList } from "./types";
import { useEngineList, type EngineList } from "./useEngineList";

/** apps.list: relê sozinho só enquanto o motor mede tamanhos de pastas. */
export const useApps = (): EngineList<AppList> => useEngineList<AppList>("apps.list", (d) => d.sizes_pending);

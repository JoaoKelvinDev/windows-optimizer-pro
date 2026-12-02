import type { StartupList } from "./types";
import { useEngineList, type EngineList } from "./useEngineList";

/** startup.list: relê sozinho só enquanto há assinaturas digitais em verificação. */
export const useStartup = (): EngineList<StartupList> => useEngineList<StartupList>("startup.list", (d) => d.signatures_pending);

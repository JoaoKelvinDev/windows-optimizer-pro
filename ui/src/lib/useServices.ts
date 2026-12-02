import type { ServiceList } from "./types";
import { useEngineList, type EngineList } from "./useEngineList";

/** services.list: relê sozinho só enquanto há assinaturas digitais em verificação. */
export const useServices = (): EngineList<ServiceList> => useEngineList<ServiceList>("services.list", (d) => d.signatures_pending);

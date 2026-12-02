import { useEffect, useState } from "react";

/** true quando a janela está minimizada (evento do app) ou a página está oculta. */
export function useAppHidden(): boolean {
  const [hidden, setHidden] = useState(false);
  useEffect(() => {
    const onApp = (e: Event) => setHidden((e as CustomEvent<string>).detail === "hidden");
    const onDoc = () => setHidden(document.visibilityState === "hidden");
    window.addEventListener("wop:visibility", onApp);
    document.addEventListener("visibilitychange", onDoc);
    return () => {
      window.removeEventListener("wop:visibility", onApp);
      document.removeEventListener("visibilitychange", onDoc);
    };
  }, []);
  return hidden;
}

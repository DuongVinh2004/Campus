"use client";

import { useEffect, useState } from "react";
import { useFeatureSwitch } from "@/lib/features";
import { useT } from "@/lib/i18n";
import { acceptInstallOffer, useInstallOffer } from "@/lib/pwa-install";

export function isIos(userAgent: string): boolean {
  return /iphone|ipad|ipod/i.test(userAgent);
}

export function isStandalone(): boolean {
  return typeof window !== "undefined" && (window.matchMedia?.("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true);
}

/**
 * Installing the site as an app: a button where the browser offers it, and a short how-to on iPhone and iPad, which have no
 * such offer and show device notifications only for an installed app. Nothing where it cannot be installed or already is.
 */
export function InstallPrompt() {
  const t = useT();
  const allowed = useFeatureSwitch()("web.pwa");
  const offer = useInstallOffer();
  const [ios, setIos] = useState(false);

  // Decided after mount: the server has no browser, and a different first render breaks hydration.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { setIos(isIos(navigator.userAgent) && !isStandalone()); }, []);

  if (!allowed || (!offer && !ios)) return null;
  return (
    <section className="switches" aria-labelledby="install-heading">
      <h3 id="install-heading">{t("install.title")}</h3>
      <p>{t(offer ? "install.help" : "install.ios")}</p>
      {offer && <div><button type="button" className="fluent-btn-secondary" onClick={() => void acceptInstallOffer()}>{t("install.button")}</button></div>}
    </section>
  );
}

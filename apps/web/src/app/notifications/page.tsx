"use client";
import { SettingsNavigation } from "@/components/shared/SettingsNavigation";
import { AppShell } from "@/components/AppShell";
import { InstallPrompt } from "@/components/InstallPrompt";
import { NotificationCenter } from "@/features/notifications/NotificationCenter";
import { NotificationsInbox } from "@/features/notifications/NotificationsInbox";
import { ReminderPreferencesForMe } from "@/features/notifications/ReminderPreferences";
import { PushNotificationToggle } from "@/features/notifications/PushNotificationToggle";
import { OPS_ENABLED } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";
export default function NotificationsPage() {
  const t = useT();
  if (OPS_ENABLED) return <AppShell activeNav="notifications"><NotificationsInbox settings={<><ReminderPreferencesForMe /><PushNotificationToggle /><InstallPrompt /></>} /></AppShell>;
  return <AppShell activeNav="notifications"><div className="campus-settings-page"><header className="campus-page-heading"><div data-eyebrow={t("notifc.eyebrow")}><h1>{t("notifc.title")}</h1><p>{t("notifc.lead")}</p></div></header><SettingsNavigation active="notifications" /><NotificationCenter /></div></AppShell>; }

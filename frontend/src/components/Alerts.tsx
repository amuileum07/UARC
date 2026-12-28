import { t } from "../lib/i18n";
import { actionAlerts } from "../lib/runStatus";
import { useWorkspaceActions } from "../workspace";

/** Failed actions, shown regardless of which panels are open. */
export function Alerts() {
  const { problems, fieldIssue } = useWorkspaceActions();
  const alerts = actionAlerts(problems);
  if (!alerts.length) return null;
  return (
    <div className="alerts">
      {alerts.map(([key, message]) => (
        <div className="alert" key={key}>
          <p role="alert">{message}</p>
          <button type="button" onClick={() => fieldIssue(key, "")}>
            {t("닫기")}
          </button>
        </div>
      ))}
    </div>
  );
}

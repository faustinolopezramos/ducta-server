import { IconAlertTriangle } from "@tabler/icons-react";
import { usePlatformInfo } from "../../api/queries";
import { SkeletonText } from "../../components/ui/Skeleton";
import { shortOsVersion } from "../../utils/osVersion";

interface Row {
  label: string;
  value: string;
  title?: string;
  warn?: boolean;
}

/**
 * Settings › About: the version and the runtime the server found — OS, Python,
 * Git, and for Spark projects Java and PySpark. It used to be the first screen
 * of a setup wizard that asked nothing; here it is when someone needs it.
 */
export function AboutPanel() {
  const { data: platform, isLoading, isError } = usePlatformInfo();

  const rows: Row[] = [{ label: "Ducta", value: `v${__APP_VERSION__}` }];
  // The server gives the interpreter, Java and PySpark only to a browser on its
  // own machine; elsewhere those fields come back empty, so their rows are left out.
  const withheld = Boolean(platform) && !platform?.python;
  if (platform) {
    const os = shortOsVersion(platform.os_version);
    rows.push(
      { label: "OS", value: `${platform.os} ${platform.arch}${os ? ` · ${os}` : ""}`, title: platform.os_version || undefined },
      ...(withheld ? [] : [{ label: "Python", value: platform.python }]),
      {
        label: "Git",
        value: platform.git_available ? platform.git_version ?? "available" : "Not found on PATH",
        title: platform.git_path ?? undefined,
        warn: !platform.git_available,
      },
    );
    // What breaks a local run most often; only callers on this machine get these fields.
    if (!withheld) {
      rows.push(
        {
          label: "Java",
          value: platform.java ? String(platform.java) : platform.pyspark ? "Not found (JAVA_HOME or PATH)" : "Not checked (no PySpark)",
          warn: Boolean(platform.pyspark) && !platform.java,
        },
        { label: "PySpark", value: platform.pyspark ?? "Not installed", warn: (platform.stack_problems?.length ?? 0) > 0 },
      );
    }
  }
  const problems: string[] = platform?.stack_problems ?? [];

  return (
    <section className="about" aria-label="About this installation">
      <dl className="about-list">
        {rows.map((row) => (
          <div key={row.label} className="about-row">
            <dt>{row.label}</dt>
            <dd title={row.title} className={row.warn ? "is-warn" : undefined}>
              {row.warn && <IconAlertTriangle size={14} aria-hidden="true" />}
              {row.value}
            </dd>
          </div>
        ))}
      </dl>
      {isLoading && <SkeletonText lines={4} />}
      {isError && <p role="alert" className="about-note">Could not reach the server to read its runtime.</p>}
      {withheld && <p className="about-note">Some details, such as the Python version, are shown only on the server's own machine.</p>}
      {problems.length > 0 && (
        <div role="note" className="about-note">
          <strong>Spark may not run as installed.</strong>
          <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
    </section>
  );
}

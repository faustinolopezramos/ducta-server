import { useState } from "react";
import { colors } from "../theme/tokens";
import { PermittedButton } from "../components/ui/PermittedButton";
import { Button } from "../components/ui";
import { CopyButton } from "../components/Certificate/CopyButton";
import { GitIdentityDialog } from "../components/Git/GitIdentityDialog";
import { PageHeader } from "../components/ui/PageHeader";
import { PageContainer } from "../components/ui/PageContainer";
import { Panel } from "../components/ui/Panel";
import { SkeletonText } from "../components/ui/Skeleton";
import { EmptyState } from "../components/ui/EmptyState";
import { IconCircleCheck, IconGitBranch, IconGitCommit } from "@tabler/icons-react";
import { FileTree } from "../components/FileTree";
import { useGitStatus, useGitLog, useGitAvailable } from "../api/queries";
import { useGitStage, useGitCommitChanges, useGitInit, useGitPull, useGitPush } from "../api/mutations";
import { useSourceStore } from "../store/workspace";
import type { SectionTitleProps } from "../types/pages";
import "./GitPage.styles.css";

// ─────────────────────────────────────────────
// GIT PAGE — /workspace/git
//
// Left:  Working tree status + Stage/Commit + commit history
// Right: Remote repository status + connector
// ─────────────────────────────────────────────

// The same small section label as the rest of the app ("NEEDS ATTENTION"):
// it used to be larger and carry an icon, here only.
function SectionTitle({ children }: SectionTitleProps) {
  return <h2 className="dash-section-title">{children}</h2>;
}

function FileList({ label, files, color }: { label: string; files: string[]; color: string }) {
  if (files.length === 0) return null;
  return (
    <div className="git-page__s1">
      <div className="git-page__s17" style={{ color }}>
        {label} ({files.length})
      </div>
      <div className="git-page__s16">
        {files.map((f) => (
          <div key={f} className="git-page__s2">
            {f}
          </div>
        ))}
      </div>
    </div>
  );
}

function formatCommitTime(iso?: string): string {
  if (!iso) return "";
  const diff = Date.now() - new Date(iso).getTime();
  const m = Math.floor(diff / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

export function GitPage() {
  const sourceType = useSourceStore((s) => s.sourceType);
  const [commitMsg, setCommitMsg] = useState("");
  const [browsePath, setBrowsePath] = useState<string>("");
  const [identityOpen, setIdentityOpen] = useState(false);

  const { data: gitStatus, isLoading: statusLoading } = useGitStatus();
  // A folder that is not a repository has nothing to stage or show: saying
  // "working tree clean" there read as if every change were committed.
  const gitAvailable = useGitAvailable();
  const gitInit = useGitInit();
  const { data: gitLog, isLoading: logLoading } = useGitLog({ path: browsePath || undefined, limit: 20 });
  const { mutate: stageAll, isPending: isStaging } = useGitStage();
  const { mutate: commitChanges, isPending: isCommitting } = useGitCommitChanges();
  const { mutate: pullLatest, isPending: isPulling } = useGitPull();
  const { mutate: pushChanges, isPending: isPushing } = useGitPush();

  const staged   = gitStatus?.staged   ?? [];
  const unstaged = gitStatus?.unstaged ?? [];
  const untracked = gitStatus?.untracked ?? [];
  const totalChanged = staged.length + unstaged.length + untracked.length;
  const canCommit = staged.length > 0 && commitMsg.trim().length > 0 && !isCommitting;

  const handleStageAll = () => stageAll({});
  const handleCommit = () => {
    if (!canCommit) return;
    commitChanges({ message: commitMsg.trim() }, {
      onSuccess: () => setCommitMsg(""),
    });
  };

  return (
    <PageContainer>
      <PageHeader
        title="Git"
        description="The workspace’s repository, shared by every project in it: stage, commit and push."
        actions={gitAvailable ? <Button variant="secondary" size="sm" onClick={() => setIdentityOpen(true)}>Commit author</Button> : undefined}
      />

      {gitAvailable === false ? (
        <Panel>
          <EmptyState
            icon={IconGitBranch}
            title="This workspace is not a Git repository"
            description={
              <>
                Initialize one to stage, commit and see the history of your changes here.
                <div className="git-page__init-hint">
                  Or run it yourself in the workspace folder:{" "}
                  <span className="empty-state__command">
                    git init
                    <CopyButton label="command" value="git init" />
                  </span>
                </div>
              </>
            }
            action={
              <PermittedButton permission="git.write" variant="primary" loading={gitInit.isPending} onClick={() => gitInit.mutate(undefined)}>
                Initialize repository
              </PermittedButton>
            }
          />
        </Panel>
      ) : (
      <div className="git-page-grid">

        {/* ── Left: working tree + commit + history ── */}
        <div className="git-page__s3">

          {/* Working tree status */}
          <div>
            <SectionTitle>Working tree</SectionTitle>
            <Panel>
              {statusLoading ? (
                <SkeletonText lines={3} />
              ) : totalChanged === 0 ? (
                <EmptyState
                  icon={IconCircleCheck}
                  title="Working tree clean"
                  description="Nothing to commit. All changes are saved."
                  size="sm"
                />
              ) : (
                <>
                  <FileList label="Staged"    files={staged}    color={colors.green} />
                  <FileList label="Unstaged"  files={unstaged}  color={colors.amber} />
                  <FileList label="Untracked" files={untracked} color={colors.textMuted} />
                  {(unstaged.length > 0 || untracked.length > 0) && (
                    <div className="git-page__s4">
                      <PermittedButton permission="git.write" variant="ghost" size="sm" onClick={handleStageAll} disabled={isStaging}>
                        {isStaging ? "Staging…" : `Stage all (${unstaged.length + untracked.length} files)`}
                      </PermittedButton>
                    </div>
                  )}
                </>
              )}
            </Panel>
          </div>

          {/* Commit */}
          <div>
            <SectionTitle>Commit</SectionTitle>
            <Panel className={staged.length > 0 ? "git-commit-panel--armed" : undefined}>
              <div className="git-page__s5">
                {staged.length > 0
                  ? `${staged.length} file${staged.length !== 1 ? "s" : ""} staged`
                  : totalChanged > 0
                    ? "Stage files above before committing."
                    : "Nothing to commit."}
              </div>
              <textarea
                value={commitMsg}
                onChange={(e) => setCommitMsg(e.target.value)}
                placeholder="Commit message…"
                disabled={staged.length === 0}
                rows={3}
                className="git-page__s18" style={{ opacity: staged.length === 0 ? 0.5 : 1 }}
              />
              <PermittedButton permission="git.write"
                variant="primary"
                size="sm"
                onClick={handleCommit}
                disabled={!canCommit}
                loading={isCommitting}
              >
                Commit
              </PermittedButton>
            </Panel>
          </div>

          {/* Commit history */}
          <div>
            <SectionTitle>
              Commit history
              {browsePath && (
                <span className="git-page__s6">
                  {browsePath}{" "}
                  <button
                    onClick={() => setBrowsePath("")}
                    aria-label="Clear file filter"
                    title="Show all commits"
                    className="git-page__s7"
                  >
                    ✕
                  </button>
                </span>
              )}
            </SectionTitle>
            <Panel flush>
              {logLoading ? (
                <div className="git-loading-block">
                  <SkeletonText lines={4} />
                </div>
              ) : !gitLog?.commits?.length ? (
                <EmptyState
                  icon={IconGitCommit}
                  size="sm"
                  title={browsePath ? "No commits touch this file" : "No commits yet"}
                  description={
                    browsePath
                      ? "Clear the file filter to see the whole history."
                      : "Commit your staged changes to start the history."
                  }
                />
              ) : (
                gitLog.commits.map((commit: any, i: number) => (
                  <div
                    key={commit.sha}
                    className="git-page__s19" style={{ borderBottom: i < gitLog.commits.length - 1 ? `1px solid ${colors.border}` : "none" }}
                  >
                    <code className="git-page__s8">
                      {commit.short_sha ?? commit.sha?.slice(0, 7)}
                    </code>
                    <div className="git-page__s9">
                      {commit.message}
                    </div>
                    <div className="git-page__s10">
                      {commit.author}
                    </div>
                    <div className="git-page__s11">
                      {formatCommitTime(commit.timestamp)}
                    </div>
                  </div>
                ))
              )}
            </Panel>
          </div>
        </div>

        {/* ── Right sidebar: remote controls ── */}
        <div className="git-page__s12">
          <div>
            <SectionTitle>Remote</SectionTitle>
            {sourceType !== "git" && (
              <p className="git-page__s13">
                This workspace is a local folder, so pull and push from a terminal. Open it from a Git URL to do both here.
              </p>
            )}
            {sourceType === "git" && (
              <div className="git-page__s14">
                <PermittedButton permission="git.write" variant="ghost" size="sm" onClick={() => pullLatest(undefined)} disabled={isPulling} className="u-flex-1">
                  {isPulling ? "Pulling…" : "↓ Pull"}
                </PermittedButton>
                <PermittedButton permission="git.write" variant="ghost" size="sm" onClick={() => pushChanges(undefined)} disabled={isPushing} className="u-flex-1">
                  {isPushing ? "Pushing…" : "↑ Push"}
                </PermittedButton>
              </div>
            )}
          </div>
          <div>
            <SectionTitle>Repository files</SectionTitle>
            <Panel flush className="git-filetree-panel">
              {/* Folders a run writes fold away, as in Code. */}
              <FileTree activePath={browsePath} onSelectFile={setBrowsePath} generated={["logs", "data", "models", ".ducta"]} />
            </Panel>
            <p className="git-page__s15">
              Select a file to filter the commit history.
            </p>
          </div>
        </div>
      </div>
      )}
      {identityOpen && <GitIdentityDialog onClose={() => setIdentityOpen(false)} />}
    </PageContainer>
  );
}

import { useCallback, useEffect, useState } from "react";
import {
  GitMerge,
  CheckCircle,
  XCircle,
  AlertCircle,
  Send,
  MessageSquare,
  User,
  Clock,
  Plus,
  Minus,
  Edit,
} from "lucide-react";

interface Proposal {
  proposal_id: string;
  draft_id: string;
  ontology_uri: string;
  summary: string;
  author: string;
  reviewer: string | null;
  state: "draft" | "proposed" | "approved" | "published" | "rejected";
  impact_analysis: Record<string, any>;
  shacl_validation: Record<string, any>;
  created_at: string;
  updated_at: string;
  comments: Record<string, any>[];
}

interface DiffChange {
  type: "added" | "removed" | "modified";
  element: string;
  details?: Record<string, any>;
}

export function ProposalReview({ proposalId }: { proposalId: string }) {
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [diff, setDiff] = useState<DiffChange[]>([]);
  const [selectedElement, setSelectedElement] = useState<string | null>(null);
  const [commentText, setCommentText] = useState("");

  const generateDiff = useCallback((prop: Proposal) => {
    const changes: DiffChange[] = [];

    // Generate diff from impact analysis
    if (prop.impact_analysis) {
      if (prop.impact_analysis.class_adds > 0) {
        changes.push({ type: "added", element: `类 (${prop.impact_analysis.class_adds})` });
      }
      if (prop.impact_analysis.class_removals > 0) {
        changes.push({ type: "removed", element: `类 (${prop.impact_analysis.class_removals})` });
      }
      if (prop.impact_analysis.property_changes > 0) {
        changes.push({ type: "modified", element: `属性 (${prop.impact_analysis.property_changes})` });
      }
      if (prop.impact_analysis.restriction_changes > 0) {
        changes.push({ type: "modified", element: `限制 (${prop.impact_analysis.restriction_changes})` });
      }
    }

    setDiff(changes);
  }, []);

  const loadProposal = useCallback(async () => {
    try {
      const response = await fetch(`/api/ontology/proposals/${proposalId}`);
      if (response.ok) {
        const data = await response.json();
        setProposal(data);
        generateDiff(data);
      }
    } catch (error) {
      console.error("Failed to load proposal:", error);
    }
  }, [proposalId, generateDiff]);

  useEffect(() => {
    let ignore = false;
    async function fetchInitial() {
      try {
        const response = await fetch(`/api/ontology/proposals/${proposalId}`);
        if (response.ok) {
          const data = await response.json();
          if (!ignore) {
            setProposal(data);
            generateDiff(data);
          }
        }
      } catch (error) {
        console.error("Failed to load proposal:", error);
      }
    }
    void fetchInitial();
    return () => { ignore = true; };
  }, [proposalId, generateDiff]);

  const addComment = useCallback(async () => {
    if (!selectedElement || !commentText || !proposal) return;
    try {
      const response = await fetch(`/api/ontology/proposals/${proposal.proposal_id}/comment`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          element_uri: selectedElement,
          text: commentText,
          author: "user",
        }),
      });
      if (response.ok) {
        setCommentText("");
        loadProposal();
      }
    } catch (error) {
      console.error("Failed to add comment:", error);
      alert("添加评论失败");
    }
  }, [selectedElement, commentText, proposal, loadProposal]);

  const approveProposal = useCallback(async () => {
    if (!proposal) return;
    try {
      const response = await fetch(`/api/ontology/proposals/${proposal.proposal_id}/approve`, {
        method: "POST",
      });
      if (response.ok) {
        alert("提案已批准");
        loadProposal();
      }
    } catch (error) {
      console.error("Failed to approve proposal:", error);
      alert("批准提案失败");
    }
  }, [proposal, loadProposal]);

  const rejectProposal = useCallback(async () => {
    if (!proposal) return;
    try {
      const response = await fetch(`/api/ontology/proposals/${proposal.proposal_id}/reject`, {
        method: "POST",
      });
      if (response.ok) {
        alert("提案已拒绝");
        loadProposal();
      }
    } catch (error) {
      console.error("Failed to reject proposal:", error);
      alert("拒绝提案失败");
    }
  }, [proposal, loadProposal]);

  const publishProposal = useCallback(async () => {
    if (!proposal) return;
    try {
      const response = await fetch(`/api/ontology/proposals/${proposal.proposal_id}/publish`, {
        method: "POST",
      });
      if (response.ok) {
        alert("提案已发布");
        loadProposal();
      }
    } catch (error) {
      console.error("Failed to publish proposal:", error);
      alert("发布提案失败");
    }
  }, [proposal, loadProposal]);

  const getChangeIcon = (type: string) => {
    switch (type) {
      case "added":
        return <Plus size={14} color="#2ba471" />;
      case "removed":
        return <Minus size={14} color="#d54941" />;
      case "modified":
        return <Edit size={14} color="#e37318" />;
      default:
        return null;
    }
  };

  const getStateIcon = (state: string) => {
    switch (state) {
      case "published":
        return <CheckCircle size={20} color="#2ba471" />;
      case "approved":
        return <CheckCircle size={20} color="#0052d9" />;
      case "rejected":
        return <XCircle size={20} color="#d54941" />;
      case "proposed":
        return <AlertCircle size={20} color="#e37318" />;
      default:
        return <Clock size={20} color="rgba(0, 0, 0, 0.6)" />;
    }
  };

  const containerStyle: React.CSSProperties = {
    display: "flex",
    flexDirection: "column",
    height: "100%",
    background: "#eeeeee",
    padding: "20px",
    overflow: "auto",
  };

  const headerStyle: React.CSSProperties = {
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: "20px",
    paddingBottom: "16px",
    borderBottom: "1px solid rgba(0, 0, 0, 0.12)",
  };

  const titleStyle: React.CSSProperties = {
    margin: 0,
    color: "rgba(0, 0, 0, 0.9)",
    fontSize: "20px",
    fontWeight: "700",
  };

  const contentStyle: React.CSSProperties = {
    display: "flex",
    gap: "20px",
    flex: 1,
    minHeight: 0,
  };

  const diffPanelStyle: React.CSSProperties = {
    flex: 1,
    background: "rgba(255, 255, 255, 0.8)",
    borderRadius: "8px",
    border: "1px solid rgba(54, 110, 244, 0.12)",
    padding: "16px",
    overflow: "auto",
  };

  const commentsPanelStyle: React.CSSProperties = {
    width: "clamp(260px, 24vw, 320px)",
    background: "rgba(255, 255, 255, 0.8)",
    borderRadius: "8px",
    border: "1px solid rgba(54, 110, 244, 0.12)",
    padding: "16px",
    display: "flex",
    flexDirection: "column",
  };

  const diffItemStyle: React.CSSProperties = {
    display: "flex",
    alignItems: "center",
    gap: "10px",
    padding: "10px 12px",
    borderRadius: "6px",
    background: "rgba(255, 255, 255, 0.6)",
    marginBottom: "8px",
    cursor: "pointer",
    transition: "160ms ease",
  };

  const buttonStyle: React.CSSProperties = {
    display: "inline-flex",
    alignItems: "center",
    gap: "6px",
    padding: "8px 14px",
    borderRadius: "6px",
    border: "1px solid rgba(54, 110, 244, 0.2)",
    background: "rgba(0, 82, 217, 0.1)",
    color: "rgba(0, 0, 0, 0.9)",
    fontSize: "12px",
    fontWeight: "600",
    cursor: "pointer",
    transition: "160ms ease",
  };

  const textareaStyle: React.CSSProperties = {
    width: "100%",
    padding: "10px 12px",
    borderRadius: "6px",
    border: "1px solid rgba(54, 110, 244, 0.2)",
    background: "rgba(255, 255, 255, 0.8)",
    color: "rgba(0, 0, 0, 0.9)",
    fontSize: "13px",
    resize: "vertical",
    minHeight: "80px",
  };

  if (!proposal) {
    return (
      <div style={containerStyle}>
        <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: "14px" }}>正在加载提案...</div>
      </div>
    );
  }

  return (
    <div style={containerStyle}>
      <div style={headerStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
          {getStateIcon(proposal.state)}
          <div>
            <h1 style={titleStyle}>{proposal.summary}</h1>
            <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: "12px", marginTop: "4px" }}>
              {proposal.author} • {new Date(proposal.created_at).toLocaleString()}
            </div>
          </div>
        </div>
        <div style={{ display: "flex", gap: "8px" }}>
          {proposal.state === "proposed" && (
            <>
              <button style={buttonStyle} onClick={approveProposal}>
                <CheckCircle size={12} />
                批准
              </button>
              <button style={buttonStyle} onClick={rejectProposal}>
                <XCircle size={12} />
                拒绝
              </button>
            </>
          )}
          {proposal.state === "approved" && (
            <button style={buttonStyle} onClick={publishProposal}>
              <Send size={12} />
              发布
            </button>
          )}
        </div>
      </div>

      <div style={contentStyle}>
        <div style={diffPanelStyle}>
          <h2 style={{ margin: "0 0 16px", color: "rgba(0, 0, 0, 0.9)", fontSize: "14px", fontWeight: "600" }}>
            <GitMerge size={16} style={{ marginRight: "8px", verticalAlign: "middle" }} />
            差异对比视图
          </h2>
          {diff.length === 0 ? (
            <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: "13px" }}>未检测到更改</div>
          ) : (
            diff.map((change, index) => (
              <div
                key={index}
                style={{
                  ...diffItemStyle,
                  border: selectedElement === change.element ? "1px solid rgba(0, 82, 217, 0.4)" : "1px solid transparent",
                }}
                onClick={() => setSelectedElement(change.element)}
              >
                {getChangeIcon(change.type)}
                <div style={{ flex: 1 }}>
                  <div style={{ color: "rgba(0, 0, 0, 0.9)", fontSize: "13px", fontWeight: "600" }}>
                    {change.element}
                  </div>
                  <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: "11px" }}>
                    {change.type}
                  </div>
                </div>
              </div>
            ))
          )}

          <div style={{ marginTop: "20px", paddingTop: "16px", borderTop: "1px solid rgba(0, 0, 0, 0.12)" }}>
            <h3 style={{ margin: "0 0 12px", color: "rgba(0, 0, 0, 0.9)", fontSize: "13px", fontWeight: "600" }}>
              影响分析
            </h3>
            <pre style={{ background: "rgba(255, 255, 255, 0.8)", padding: "12px", borderRadius: "6px", color: "rgba(0, 0, 0, 0.9)", fontSize: "12px", overflow: "auto" }}>
              {JSON.stringify(proposal.impact_analysis, null, 2)}
            </pre>
          </div>

          <div style={{ marginTop: "16px" }}>
            <h3 style={{ margin: "0 0 12px", color: "rgba(0, 0, 0, 0.9)", fontSize: "13px", fontWeight: "600" }}>
              SHACL 校验
            </h3>
            <pre style={{ background: "rgba(255, 255, 255, 0.8)", padding: "12px", borderRadius: "6px", color: "rgba(0, 0, 0, 0.9)", fontSize: "12px", overflow: "auto" }}>
              {JSON.stringify(proposal.shacl_validation, null, 2)}
            </pre>
          </div>
        </div>

        <div style={commentsPanelStyle}>
          <h2 style={{ margin: "0 0 16px", color: "rgba(0, 0, 0, 0.9)", fontSize: "14px", fontWeight: "600" }}>
            <MessageSquare size={16} style={{ marginRight: "8px", verticalAlign: "middle" }} />
            评论 ({proposal.comments.length})
          </h2>
          <div style={{ flex: 1, overflow: "auto", marginBottom: "12px" }}>
            {proposal.comments.length === 0 ? (
              <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: "13px" }}>暂无评论</div>
            ) : (
              proposal.comments.map((comment) => (
                <div
                  key={comment.id}
                  style={{
                    padding: "10px",
                    background: "rgba(255, 255, 255, 0.6)",
                    borderRadius: "6px",
                    marginBottom: "8px",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: "6px", marginBottom: "4px" }}>
                    <User size={12} color="rgba(0, 0, 0, 0.6)" />
                    <span style={{ color: "rgba(0, 0, 0, 0.9)", fontSize: "12px", fontWeight: "600" }}>
                      {comment.author}
                    </span>
                  </div>
                  <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: "12px", marginBottom: "4px" }}>{comment.text}</div>
                  <div style={{ color: "rgba(0, 0, 0, 0.4)", fontSize: "10px" }}>
                    {new Date(comment.created_at).toLocaleString()}
                  </div>
                </div>
              ))
            )}
          </div>
          {selectedElement && (
            <div>
              <textarea
                placeholder="添加评论..."
                value={commentText}
                onChange={(e) => setCommentText(e.target.value)}
                style={textareaStyle}
              />
              <button style={buttonStyle} onClick={addComment} disabled={!commentText}>
                <Send size={12} />
                添加评论
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

import { Component } from "react";
import { styles } from "../theme/tokens";
import Logger from "../utils/logger";
import { IconAlertCircle } from "@tabler/icons-react";
import "./ErrorBoundary.styles.css";

// ─────────────────────────────────────────────
// Enhanced Error Boundary Component
// - Catches React render errors
// - Provides recovery options
// - Logs to centralized logger
// - Shows user-friendly UI
// ─────────────────────────────────────────────

interface ErrorBoundaryProps {
  children: React.ReactNode;
  onError?: (error: Error, errorId: string) => void;
  onReset?: () => void;
}

interface ErrorBoundaryState {
  hasError: boolean;
  error: Error | null;
  errorInfo: React.ErrorInfo | null;
  errorId: string | null;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = {
      hasError: false,
      error: null,
      errorInfo: null,
      errorId: null,
    };
  }

  static getDerivedStateFromError(_error: Error) {
    return { hasError: true };
  }

  componentDidCatch(error: Error, errorInfo: React.ErrorInfo) {
    const errorId = `error-${Date.now()}`;
    this.setState({
      error,
      errorInfo,
      errorId,
    });

    // Log to centralized logger
    Logger.error("React Error Boundary caught error", undefined, {
      message: error.message,
      stack: error.stack,
      componentStack: errorInfo.componentStack,
      errorId,
      timestamp: new Date().toISOString(),
    });

    // Optional: Send to error tracking service
    if (this.props.onError) {
      this.props.onError(error, errorId);
    }
  }

  handleReset = () => {
    this.setState({
      hasError: false,
      error: null,
      errorInfo: null,
      errorId: null,
    });

    if (this.props.onReset) {
      this.props.onReset();
    }
  };

  handleReload = () => {
    globalThis.location.reload();
  };

  handleGoHome = () => {
    globalThis.location.assign("/");
  };

  render() {
    if (this.state.hasError) {
      const isDev = import.meta.env.MODE === "development";

      return (
        <div
          className="error-boundary__s11" style={{ fontFamily: styles.fontSans.fontFamily }}
          >
          <div
            className="error-boundary__s9"
            >
            {/* Icon */}
            <div
              className="error-boundary__s1"
              >
              <IconAlertCircle size={64} />
            </div>

            {/* Title */}
            <h2
              className="error-boundary__s2"
              >
              An unexpected error occurred
            </h2>

            {/* Message */}
            <p
              className="error-boundary__s3"
              >
              We encountered a problem rendering this screen. Use the following ID for support:
              <br />
              <code
                className="error-boundary__s4"
                >
                {this.state.errorId}
              </code>
            </p>

            {/* Error details (dev only) */}
            {isDev && this.state.error && (
              <details
                className="error-boundary__s10"
                >
                <summary
                  className="error-boundary__s5"
                  >
                  Technical details (development only)
                </summary>
                <pre
                  className="error-boundary__s6"
                  >
                  {this.state.error.toString()}
                  {"\n\n"}
                  {this.state.errorInfo?.componentStack}
                </pre>
              </details>
            )}

            {/* Actions */}
            <div
              className="error-boundary__s7"
              >
              <button
                onClick={this.handleReset}
                className="error-boundary__s12" style={{ fontFamily: styles.fontSans.fontFamily }}
                onMouseEnter={(e: React.MouseEvent<HTMLButtonElement>) => (e.currentTarget.style.opacity = "0.9")}
                onMouseLeave={(e: React.MouseEvent<HTMLButtonElement>) => (e.currentTarget.style.opacity = "1")}
              >
                Retry
              </button>
              <button
                onClick={this.handleReload}
                className="error-boundary__s13" style={{ fontFamily: styles.fontSans.fontFamily }}
                onMouseEnter={(e: React.MouseEvent<HTMLButtonElement>) => (e.currentTarget.style.opacity = "0.8")}
                onMouseLeave={(e: React.MouseEvent<HTMLButtonElement>) => (e.currentTarget.style.opacity = "1")}
              >
                Reload application
              </button>
              <button
                onClick={this.handleGoHome}
                className="error-boundary__s14" style={{ fontFamily: styles.fontSans.fontFamily }}
                onMouseEnter={(e: React.MouseEvent<HTMLButtonElement>) => (e.currentTarget.style.opacity = "0.8")}
                onMouseLeave={(e: React.MouseEvent<HTMLButtonElement>) => (e.currentTarget.style.opacity = "1")}
              >
                Go to home
              </button>
            </div>

            {/* Help text */}
            <p
              className="error-boundary__s8"
              >
              If the problem persists, share the ID with the support team.
            </p>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}

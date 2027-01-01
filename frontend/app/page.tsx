"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import MarkdownMessage from "./components/MarkdownMessage";
import {
  ShieldAlert,
  Scale,
  Send,
  User,
  LogOut,
  FileText,
  Database,
  Lock,
  Layers,
  CheckCircle,
  AlertTriangle,
  Eye,
  EyeOff,
  LogIn
} from "lucide-react";

interface AuthenticatedUser {
  username: string;
  role: string;
  matters: string[];
  display_name: string;
}

const DEMO_USERS: AuthenticatedUser[] = [
  { username: "gc.sharma", role: "general_counsel", matters: ["*"], display_name: "General Counsel" },
  { username: "adv.rao", role: "corporate_counsel", matters: ["MTR-017"], display_name: "Corporate Counsel (Falcon deal team)" },
  { username: "adv.nair", role: "corporate_counsel", matters: ["MTR-031"], display_name: "Corporate Counsel (Meridian team)" },
  { username: "adv.khan", role: "litigation_counsel", matters: ["MTR-031", "MTR-044"], display_name: "Litigation Counsel (Meridian + NovaGen)" },
  { username: "adv.iyer", role: "litigation_counsel", matters: ["MTR-044"], display_name: "Litigation Counsel (NovaGen only)" },
  { username: "comp.deshpande", role: "compliance_officer", matters: ["MTR-023"], display_name: "Compliance Officer (Harbor team)" },
  { username: "comp.bose", role: "compliance_officer", matters: [], display_name: "Compliance Officer (no matters)" },
  { username: "para.sneha", role: "paralegal", matters: ["MTR-017"], display_name: "Paralegal (assigned to Falcon)" }
];

interface SourceCitation {
  source_document: string;
  section_title: string;
  collection: string;
}

interface Message {
  id: string;
  sender: "user" | "bot";
  text: string;
  sources?: SourceCitation[];
  retrievalType?: "hybrid_rag" | "sql_rag";
  accessStatus?: "ok" | "role_restricted" | "no_accessible_results" | "error";
  timestamp: string;
}

const TOKEN_STORAGE_KEY = "counselbot_access_token";
const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export default function Home() {
  const [currentUser, setCurrentUser] = useState<AuthenticatedUser | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [accessibleCollections, setAccessibleCollections] = useState<string[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [inputQuery, setInputQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [hydratingSession, setHydratingSession] = useState(true);

  // Credentials login form state
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);

  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const hydrateSessionFromToken = useCallback(async (savedToken: string) => {
    const meRes = await fetch(`${API_URL}/me`, {
      headers: { Authorization: `Bearer ${savedToken}` }
    });
    if (!meRes.ok) {
      throw new Error("Session expired or invalid");
    }
    const meData = await meRes.json();
    const verifiedUser: AuthenticatedUser = {
      username: meData.username,
      role: meData.role,
      matters: meData.matters ?? [],
      display_name: meData.display_name || meData.username
    };
    setToken(savedToken);
    setCurrentUser(verifiedUser);
    setAccessibleCollections(meData.accessible_collections ?? []);
    return verifiedUser;
  }, []);

  // Re-hydrate existing session from sessionStorage on initial mount
  useEffect(() => {
    const savedToken = typeof window !== "undefined" ? sessionStorage.getItem(TOKEN_STORAGE_KEY) : null;
    if (!savedToken) {
      setHydratingSession(false);
      return;
    }

    hydrateSessionFromToken(savedToken)
      .then((verifiedUser) => {
        setMessages([
          {
            id: "welcome",
            sender: "bot",
            text: `Welcome back, ${verifiedUser.display_name}. CounselBot is ready with role-based and ethical-wall security enforced.`,
            timestamp: new Date().toLocaleTimeString()
          }
        ]);
      })
      .catch(() => {
        sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      })
      .finally(() => {
        setHydratingSession(false);
      });
  }, [hydrateSessionFromToken]);

  const authenticate = async (loginUsername: string, loginPassword: string) => {
    const trimmedUser = loginUsername.trim();
    if (!trimmedUser || !loginPassword) {
      setLoginError("Please enter both username and password.");
      return;
    }

    try {
      setLoading(true);
      setLoginError(null);

      const res = await fetch(`${API_URL}/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: trimmedUser,
          password: loginPassword
        })
      });

      if (!res.ok) {
        const errPayload = await res.json().catch(() => ({}));
        throw new Error(errPayload.detail || "Invalid username or password.");
      }

      const data = await res.json();
      const accessToken: string = data.access_token;
      sessionStorage.setItem(TOKEN_STORAGE_KEY, accessToken);

      // Derive identity, role, matters, and collections strictly from the server-verified JWT
      const verifiedUser = await hydrateSessionFromToken(accessToken);

      setUsername("");
      setPassword("");
      setMessages([
        {
          id: "welcome",
          sender: "bot",
          text: `Welcome, ${verifiedUser.display_name}. CounselBot is ready with role-based and ethical-wall security enforced.`,
          timestamp: new Date().toLocaleTimeString()
        }
      ]);
    } catch (err) {
      console.error(err);
      sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      const message =
        err instanceof TypeError
          ? `Could not connect to the backend at ${API_URL}. Ensure the API server is running.`
          : err instanceof Error
          ? err.message
          : "Authentication failed.";
      setLoginError(message);
    } finally {
      setLoading(false);
    }
  };

  const handleCredentialsSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await authenticate(username, password);
  };

  const handleDemoLogin = async (selectedUser: AuthenticatedUser) => {
    await authenticate(selectedUser.username, "demo@123");
  };

  const handleLogout = (reason?: string) => {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    setCurrentUser(null);
    setToken(null);
    setMessages([]);
    setAccessibleCollections([]);
    setInputQuery("");
    setLoginError(reason ?? null);
  };

  const handleSendMessage = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!inputQuery.trim() || !token || loading) return;

    const userMessage: Message = {
      id: Date.now().toString(),
      sender: "user",
      text: inputQuery.trim(),
      timestamp: new Date().toLocaleTimeString()
    };

    setMessages((prev) => [...prev, userMessage]);
    setInputQuery("");
    setLoading(true);

    try {
      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ question: userMessage.text })
      });

      if (res.status === 401) {
        handleLogout("Your session has expired. Please sign in again.");
        return;
      }

      if (!res.ok) {
        throw new Error("Chat request failed");
      }

      const data = await res.json();
      const botMessage: Message = {
        id: (Date.now() + 1).toString(),
        sender: "bot",
        text: data.answer,
        sources: data.sources,
        retrievalType: data.retrieval_type,
        accessStatus: data.access_status,
        timestamp: new Date().toLocaleTimeString()
      };

      setMessages((prev) => [...prev, botMessage]);
    } catch (err) {
      console.error(err);
      setMessages((prev) => [
        ...prev,
        {
          id: (Date.now() + 1).toString(),
          sender: "bot",
          text: "An error occurred connecting to the security and retrieval backend.",
          accessStatus: "error",
          timestamp: new Date().toLocaleTimeString()
        }
      ]);
    } finally {
      setLoading(false);
    }
  };

  if (hydratingSession) {
    return (
      <main className="min-h-screen bg-slate-900 text-slate-300 flex items-center justify-center">
        <div className="flex items-center gap-3 text-sm">
          <div className="w-2.5 h-2.5 rounded-full bg-indigo-500 animate-ping" />
          <span>Verifying session...</span>
        </div>
      </main>
    );
  }

  if (!currentUser) {
    return (
      <main className="min-h-screen bg-slate-900 text-slate-100 flex flex-col justify-center items-center p-6">
        <div className="max-w-3xl w-full bg-slate-800 border border-slate-700 rounded-2xl p-8 shadow-2xl">
          <div className="flex items-center gap-3 mb-6">
            <div className="bg-indigo-600 p-3 rounded-xl">
              <Scale className="w-8 h-8 text-white" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-white">CounselBot</h1>
              <p className="text-sm text-slate-400">
                Veridian Legal Hub — Advanced RAG with Role & Ethical Wall Access
              </p>
            </div>
          </div>

          {/* Standard Username & Password Login Form */}
          <form onSubmit={handleCredentialsSubmit} className="bg-slate-900/60 border border-slate-700/80 rounded-xl p-5 mb-6 space-y-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <LogIn className="w-4 h-4 text-indigo-400" />
              <span>Sign in with your Veridian credentials</span>
            </div>

            {loginError && (
              <div
                role="alert"
                className="flex items-center gap-2 text-xs text-rose-200 bg-rose-950/60 border border-rose-800 rounded-lg px-3 py-2.5"
              >
                <AlertTriangle className="w-4 h-4 text-rose-400 flex-shrink-0" />
                <span>{loginError}</span>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label htmlFor="username" className="block text-xs font-medium text-slate-300 mb-1">
                  Username
                </label>
                <input
                  id="username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="e.g. adv.rao"
                  disabled={loading}
                  className="w-full bg-slate-800 border border-slate-600 rounded-lg px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>

              <div>
                <label htmlFor="password" className="block text-xs font-medium text-slate-300 mb-1">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter password"
                    disabled={loading}
                    className="w-full bg-slate-800 border border-slate-600 rounded-lg px-3.5 py-2.5 pr-10 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            </div>

            <button
              type="submit"
              disabled={loading || !username.trim() || !password}
              className="w-full bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white font-medium text-sm py-2.5 rounded-lg transition flex items-center justify-center gap-2 shadow-md"
            >
              <Lock className="w-4 h-4" />
              {loading ? "Authenticating..." : "Sign In"}
            </button>
          </form>

          {/* Divider */}
          <div className="relative flex items-center justify-center my-5">
            <div className="border-t border-slate-700 w-full" />
            <span className="bg-slate-800 px-3 text-xs text-slate-400 uppercase tracking-wider whitespace-nowrap">
              Or quick demo access
            </span>
            <div className="border-t border-slate-700 w-full" />
          </div>

          <p className="text-xs text-slate-400 mb-4">
            Select one of the 8 simulated legal department accounts to authenticate (password: <code className="text-slate-300">demo@123</code>). Permissions are verified strictly server-side.
          </p>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {DEMO_USERS.map((u) => (
              <button
                key={u.username}
                type="button"
                onClick={() => handleDemoLogin(u)}
                disabled={loading}
                className="flex flex-col text-left p-3.5 bg-slate-700/60 hover:bg-indigo-600/20 hover:border-indigo-500 border border-slate-600 rounded-xl transition duration-150 disabled:opacity-50"
              >
                <div className="flex items-center justify-between w-full mb-1">
                  <span className="font-semibold text-white text-sm">{u.display_name}</span>
                  <span className="text-xs px-2 py-0.5 rounded-full bg-slate-800 text-indigo-300 border border-slate-700">
                    {u.role.replace("_", " ")}
                  </span>
                </div>
                <div className="text-xs text-slate-400 flex items-center justify-between w-full">
                  <span className="flex items-center gap-1">
                    <Lock className="w-3 h-3" />
                    Matters: {u.matters.length ? u.matters.join(", ") : "None"}
                  </span>
                  <span className="font-mono text-[11px] text-slate-500">{u.username}</span>
                </div>
              </button>
            ))}
          </div>
        </div>
      </main>
    );
  }

  return (
    <div className="flex h-screen bg-slate-950 text-slate-100 overflow-hidden font-sans">
      {/* Sidebar */}
      <aside className="w-80 bg-slate-900 border-r border-slate-800 flex flex-col justify-between p-5">
        <div>
          <div className="flex items-center gap-3 mb-6">
            <div className="bg-indigo-600 p-2.5 rounded-xl">
              <Scale className="w-6 h-6 text-white" />
            </div>
            <div>
              <h2 className="font-bold text-lg text-white">CounselBot</h2>
              <p className="text-xs text-slate-400">Veridian Legal Hub</p>
            </div>
          </div>

          {/* User Profile Card */}
          <div className="bg-slate-800/80 border border-slate-700/80 rounded-xl p-4 mb-6">
            <div className="flex items-center gap-2 mb-2 text-indigo-400 text-xs font-semibold uppercase tracking-wider">
              <User className="w-3.5 h-3.5" /> Authenticated Profile
            </div>
            <p className="font-semibold text-sm text-white">{currentUser.display_name}</p>
            <p className="text-xs text-slate-400 mb-3 font-mono">{currentUser.username}</p>

            <div className="space-y-2 pt-2 border-t border-slate-700 text-xs">
              <div>
                <span className="text-slate-400 block mb-1">Role:</span>
                <span className="inline-block bg-indigo-950 text-indigo-300 px-2 py-0.5 rounded border border-indigo-800 font-medium">
                  {currentUser.role}
                </span>
              </div>

              <div>
                <span className="text-slate-400 block mb-1">Ethical Wall (Matters):</span>
                <div className="flex flex-wrap gap-1">
                  {currentUser.matters.length > 0 ? (
                    currentUser.matters.map((m) => (
                      <span key={m} className="bg-amber-950 text-amber-300 px-2 py-0.5 rounded border border-amber-800">
                        {m}
                      </span>
                    ))
                  ) : (
                    <span className="text-slate-500 italic">None assigned</span>
                  )}
                </div>
              </div>

              <div>
                <span className="text-slate-400 block mb-1">Accessible Collections:</span>
                <div className="flex flex-wrap gap-1">
                  {accessibleCollections.map((col) => (
                    <span key={col} className="bg-slate-700 text-slate-200 px-1.5 py-0.5 rounded text-[11px]">
                      {col}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>

          {/* Quick Prompts */}
          <div className="text-xs text-slate-400 mb-2 font-medium">Test Queries:</div>
          <div className="space-y-1.5">
            <button
              onClick={() => setInputQuery("What are the standard limitation of liability terms in our vendor MSA?")}
              className="w-full text-left p-2 rounded bg-slate-800/40 hover:bg-slate-800 text-xs text-slate-300 border border-slate-800 transition"
            >
              📄 Limitation of Liability (MSA)
            </button>
            <button
              onClick={() => setInputQuery("Summarise the Falcon due diligence report key risks")}
              className="w-full text-left p-2 rounded bg-slate-800/40 hover:bg-slate-800 text-xs text-slate-300 border border-slate-800 transition"
            >
              🔒 Falcon Due Diligence (MTR-017)
            </button>
            <button
              onClick={() => setInputQuery("How many contracts are currently active?")}
              className="w-full text-left p-2 rounded bg-slate-800/40 hover:bg-slate-800 text-xs text-slate-300 border border-slate-800 transition"
            >
              📊 Active Contracts Count (SQL RAG)
            </button>
            <button
              onClick={() => setInputQuery("Show me the litigation settlement authority matrix limits")}
              className="w-full text-left p-2 rounded bg-slate-800/40 hover:bg-slate-800 text-xs text-slate-300 border border-slate-800 transition"
            >
              ⚖️ Settlement Matrix (Litigation Role Check)
            </button>
          </div>
        </div>

        <button
          onClick={() => handleLogout()}
          className="flex items-center justify-center gap-2 p-2.5 rounded-xl bg-slate-800 hover:bg-rose-950/40 text-slate-300 hover:text-rose-300 border border-slate-700 hover:border-rose-900 transition text-sm font-medium"
        >
          <LogOut className="w-4 h-4" /> Switch / Logout User
        </button>
      </aside>

      {/* Main Chat Area */}
      <section className="flex-1 flex flex-col justify-between overflow-hidden">
        {/* Header */}
        <header className="h-16 border-b border-slate-800 bg-slate-900/40 px-6 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse"></div>
            <span className="text-sm font-semibold text-slate-200">CounselBot Legal Assistant Active</span>
          </div>
          <div className="text-xs text-slate-400 flex items-center gap-3">
            <span className="flex items-center gap-1">
              <Layers className="w-3.5 h-3.5 text-indigo-400" /> Hybrid (Dense + BM25) + Rerank
            </span>
            <span className="flex items-center gap-1">
              <Database className="w-3.5 h-3.5 text-purple-400" /> Scoped SQL RAG
            </span>
          </div>
        </header>

        {/* Message Feed */}
        <div className="flex-1 overflow-y-auto p-6 space-y-4">
          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex flex-col ${msg.sender === "user" ? "items-end" : "items-start"}`}
            >
              <div
                className={`max-w-3xl rounded-2xl p-4 text-sm ${
                  msg.sender === "user"
                    ? "bg-indigo-600 text-white rounded-br-none"
                    : msg.accessStatus === "role_restricted"
                    ? "bg-rose-950/40 border border-rose-800 text-rose-200 rounded-bl-none"
                    : msg.accessStatus === "no_accessible_results"
                    ? "bg-amber-950/40 border border-amber-800 text-amber-200 rounded-bl-none"
                    : "bg-slate-800 border border-slate-700 text-slate-200 rounded-bl-none shadow-md"
                }`}
              >
                {/* Status Badges for Bot */}
                {msg.sender === "bot" && (
                  <div className="flex items-center gap-2 mb-2 pb-2 border-b border-slate-700/60 text-xs">
                    {msg.retrievalType && (
                      <span className="px-2 py-0.5 rounded bg-slate-900/60 text-indigo-300 font-mono text-[11px] border border-slate-700">
                        {msg.retrievalType === "sql_rag" ? "SQL RAG" : "Hybrid RAG"}
                      </span>
                    )}

                    {msg.accessStatus === "role_restricted" && (
                      <span className="flex items-center gap-1 text-rose-400 font-medium">
                        <ShieldAlert className="w-3.5 h-3.5" /> Role Restricted
                      </span>
                    )}
                    {msg.accessStatus === "no_accessible_results" && (
                      <span className="flex items-center gap-1 text-amber-400 font-medium">
                        <Lock className="w-3.5 h-3.5" /> No Accessible Results (Matter Wall)
                      </span>
                    )}
                    {msg.accessStatus === "ok" && (
                      <span className="flex items-center gap-1 text-emerald-400 font-medium">
                        <CheckCircle className="w-3.5 h-3.5" /> Authorized
                      </span>
                    )}
                  </div>
                )}

                {msg.sender === "bot" ? (
                  <MarkdownMessage content={msg.text} />
                ) : (
                  <div className="whitespace-pre-wrap leading-relaxed">{msg.text}</div>
                )}

                {/* Sources / Citations */}
                {msg.sources && msg.sources.length > 0 && (
                  <div className="mt-4 pt-3 border-t border-slate-700">
                    <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-2">
                      Cited Sources:
                    </span>
                    <div className="space-y-1.5">
                      {msg.sources.map((src, i) => (
                        <div
                          key={i}
                          className="flex items-center gap-2 text-xs bg-slate-900/50 p-2 rounded-lg border border-slate-700/60 text-slate-300"
                        >
                          <FileText className="w-3.5 h-3.5 text-indigo-400 flex-shrink-0" />
                          <span className="font-semibold text-white">{src.source_document}</span>
                          <span className="text-slate-400">— {src.section_title}</span>
                          <span className="ml-auto text-[10px] bg-slate-800 text-slate-300 px-1.5 py-0.5 rounded">
                            {src.collection}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
              <span className="text-[11px] text-slate-500 mt-1 px-1">{msg.timestamp}</span>
            </div>
          ))}

          {loading && (
            <div className="flex items-center gap-2 text-slate-400 text-xs p-3">
              <div className="w-2 h-2 rounded-full bg-indigo-500 animate-ping"></div>
              <span>Enforcing role & ethical-wall boundaries...</span>
            </div>
          )}
          <div ref={chatEndRef} />
        </div>

        {/* Query Input */}
        <div className="p-4 bg-slate-900/60 border-t border-slate-800">
          <form onSubmit={handleSendMessage} className="max-w-4xl mx-auto flex gap-3">
            <input
              type="text"
              value={inputQuery}
              onChange={(e) => setInputQuery(e.target.value)}
              placeholder="Ask a legal query or analytical question (e.g., Clause 12.1, Active contracts count...)"
              disabled={loading}
              className="flex-1 bg-slate-800 border border-slate-700 rounded-xl px-4 py-3 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 transition"
            />
            <button
              type="submit"
              disabled={loading || !inputQuery.trim()}
              className="bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white px-5 py-3 rounded-xl flex items-center justify-center transition shadow-lg"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}

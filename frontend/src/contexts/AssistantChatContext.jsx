/* eslint-disable react-refresh/only-export-components */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  checkHealth,
  createConversation,
  getConversation,
  sendMessageStream,
} from '../api/assistant';
import { useRuntime } from './RuntimeContext';

const STORAGE_KEY = 'assistant_conversation_id';
const AssistantChatContext = createContext(null);

const getConversationStorageKey = (userId) => `${STORAGE_KEY}:${userId ?? 'anonymous'}`;

const readStoredConversationId = (user) => {
  const scopedKey = getConversationStorageKey(user?.id ?? null);
  const scopedId = window.localStorage.getItem(scopedKey);
  if (scopedId || user?.role !== 'admin') return scopedId;

  const legacyId = window.localStorage.getItem(STORAGE_KEY);
  if (legacyId) window.localStorage.removeItem(STORAGE_KEY);
  return legacyId;
};

const summarizeTitle = (content) => {
  const normalized = content.trim().replace(/\s+/g, ' ');
  if (normalized.length <= 60) return normalized;
  return `${normalized.slice(0, 57).trim()}...`;
};

const buildStreamingDraft = () => ({
  id: 'assistant-streaming',
  role: 'assistant',
  content: '',
  created_at: new Date().toISOString(),
  isStreaming: true,
  tool_calls: [],
  source_references: [],
});

export function AssistantChatProvider({ children }) {
  const { auth, features } = useRuntime();
  const userId = auth?.user?.id ?? null;
  const conversationStorageKey = getConversationStorageKey(userId);
  const [conversationOwnerId, setConversationOwnerId] = useState(userId);
  const [conversationId, setConversationId] = useState(() => {
    if (typeof window === 'undefined') return null;
    return readStoredConversationId(auth?.user);
  });
  const [conversationTitle, setConversationTitle] = useState('Assistant');
  const [messages, setMessages] = useState([]);
  const [draftMessage, setDraftMessage] = useState(null);
  const [isLoadingConversation, setIsLoadingConversation] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const abortRef = useRef(null);
  const draftRef = useRef(null);
  const draftFrameRef = useRef(0);
  const sendingRef = useRef(false);
  const mountedRef = useRef(true);
  const shouldLoadInitialConversationRef = useRef(true);
  const conversationLoadVersionRef = useRef(0);
  const assistantEnabled = Boolean(features?.chatbot);
  const authSatisfied = !auth?.required || Boolean(auth?.authenticated);

  const healthQuery = useQuery({
    queryKey: ['assistant-health', assistantEnabled, authSatisfied],
    queryFn: checkHealth,
    enabled: assistantEnabled && authSatisfied,
    retry: 1,
    staleTime: 30_000,
    refetchInterval: 30_000,
  });

  // abortRef changes per stream; read it at unmount, not at mount.
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortRef.current?.();
      cancelAnimationFrame(draftFrameRef.current);
      draftFrameRef.current = 0;
    };
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    if (conversationOwnerId !== userId) return;
    if (conversationId) {
      window.localStorage.setItem(conversationStorageKey, conversationId);
      return;
    }
    window.localStorage.removeItem(conversationStorageKey);
  }, [conversationId, conversationOwnerId, conversationStorageKey, userId]);

  const resetDraft = useCallback(() => {
    cancelAnimationFrame(draftFrameRef.current);
    draftFrameRef.current = 0;
    draftRef.current = null;
    setDraftMessage(null);
    setIsStreaming(false);
    abortRef.current = null;
  }, []);

  // draftRef takes every chunk at once, so the done/error/EOF handlers always
  // read the full reply; the rendered draft catches up once per frame
  // instead of re-rendering every consumer per token.
  const updateDraft = useCallback((updater) => {
    const current = draftRef.current || buildStreamingDraft();
    draftRef.current = typeof updater === 'function' ? updater(current) : updater;
    if (draftFrameRef.current) return;
    draftFrameRef.current = requestAnimationFrame(() => {
      draftFrameRef.current = 0;
      if (mountedRef.current) setDraftMessage(draftRef.current);
    });
  }, []);

  const loadConversation = useCallback(async (targetConversationId) => {
    const loadVersion = ++conversationLoadVersionRef.current;
    if (abortRef.current) {
      abortRef.current();
      resetDraft();
    }

    if (!targetConversationId) {
      setMessages([]);
      setConversationTitle('Assistant');
      return null;
    }

    setIsLoadingConversation(true);
    try {
      const conversation = await getConversation(targetConversationId);
      if (loadVersion !== conversationLoadVersionRef.current) return null;
      setConversationId(conversation.conversation_id);
      setConversationTitle(conversation.title || 'Assistant');
      setMessages(conversation.messages || []);
      return conversation;
    } catch (error) {
      if (loadVersion === conversationLoadVersionRef.current && error?.response?.status === 404) {
        setConversationId(null);
        setConversationTitle('Assistant');
        setMessages([]);
      }
      throw error;
    } finally {
      if (loadVersion === conversationLoadVersionRef.current) {
        setIsLoadingConversation(false);
      }
    }
  }, [resetDraft]);

  useEffect(() => {
    if (conversationOwnerId !== userId) {
      abortRef.current?.();
      resetDraft();
      setMessages([]);
      setConversationTitle('Assistant');
      setIsLoadingConversation(false);
      const nextConversationId = typeof window === 'undefined'
        ? null
        : readStoredConversationId(auth?.user);
      setConversationId(nextConversationId);
      setConversationOwnerId(userId);
      loadConversation(nextConversationId).catch(() => {});
      return;
    }

    if (!shouldLoadInitialConversationRef.current) return;
    shouldLoadInitialConversationRef.current = false;
    if (conversationId) loadConversation(conversationId).catch(() => {});
  }, [
    auth?.user,
    conversationId,
    conversationOwnerId,
    loadConversation,
    resetDraft,
    userId,
  ]);

  const ensureConversation = useCallback(async () => {
    if (conversationId) return conversationId;
    const conversation = await createConversation();
    setConversationId(conversation.conversation_id);
    setConversationTitle(conversation.title || 'Assistant');
    setMessages([]);
    return conversation.conversation_id;
  }, [conversationId]);

  const startNewConversation = useCallback(async () => {
    if (abortRef.current) {
      abortRef.current();
    }
    resetDraft();
    const conversation = await createConversation();
    setConversationId(conversation.conversation_id);
    setConversationTitle(conversation.title || 'Assistant');
    setMessages([]);
    return conversation.conversation_id;
  }, [resetDraft]);

  const finalizeUnexpectedStreamEnd = useCallback(() => {
    const danglingDraft = draftRef.current;
    if (!danglingDraft) {
      return;
    }
    setMessages((previous) => [
      ...previous,
      {
        ...danglingDraft,
        id: `assistant-eof-${Date.now()}`,
        created_at: new Date().toISOString(),
        content: danglingDraft.content
          ? `${danglingDraft.content}\n\nStream ended unexpectedly before the assistant completed its reply.`
          : 'Stream ended unexpectedly before the assistant completed its reply.',
        isStreaming: false,
        isError: true,
      },
    ]);
    resetDraft();
  }, [resetDraft]);

  const sendMessage = useCallback(async (content) => {
    const normalizedContent = content.trim();
    // Refs, not isStreaming: a second click can land before React re-renders.
    if (!normalizedContent || sendingRef.current || draftRef.current) {
      return;
    }

    sendingRef.current = true;
    setIsStreaming(true);
    let targetConversationId;
    try {
      targetConversationId = await ensureConversation();
    } catch (error) {
      if (mountedRef.current) {
        setIsStreaming(false);
      }
      throw error;
    } finally {
      // Everything below is synchronous; draftRef guards from updateDraft on.
      sendingRef.current = false;
    }
    if (!mountedRef.current) {
      return;
    }
    const userMessage = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: normalizedContent,
      created_at: new Date().toISOString(),
    };

    setMessages((previous) => [...previous, userMessage]);
    setConversationTitle((current) => (
      !current || current === 'Assistant' || current === 'New Conversation'
        ? summarizeTitle(normalizedContent)
        : current
    ));
    setIsStreaming(true);
    // The empty draft shows with the user's message, not a frame later.
    draftRef.current = buildStreamingDraft();
    setDraftMessage(draftRef.current);

    abortRef.current = sendMessageStream(
      targetConversationId,
      normalizedContent,
      (chunk) => {
        switch (chunk.type) {
          case 'content':
            updateDraft((previous) => ({
              ...previous,
              content: `${previous.content || ''}${chunk.content || ''}`,
            }));
            break;
          case 'tool_call':
            updateDraft((previous) => ({
              ...previous,
              tool_calls: [
                ...(previous.tool_calls || []),
                {
                  type: 'call',
                  tool: chunk.tool,
                  args: chunk.params || {},
                  params: chunk.params || {},
                },
              ],
            }));
            break;
          case 'tool_result':
            updateDraft((previous) => ({
              ...previous,
              tool_calls: [
                ...(previous.tool_calls || []),
                {
                  type: 'result',
                  tool: chunk.tool,
                  status: chunk.status,
                  result: chunk.result,
                },
              ],
            }));
            break;
          case 'done': {
            const finalMessage = chunk.message || {
              ...draftRef.current,
              content: draftRef.current?.content || 'Response complete.',
              isStreaming: false,
            };
            finalMessage.tool_calls = chunk.tool_calls || finalMessage.tool_calls || [];
            finalMessage.source_references = chunk.references || finalMessage.source_references || [];
            finalMessage.isStreaming = false;
            setMessages((previous) => [...previous, finalMessage]);
            if (chunk.message?.created_at) {
              setConversationTitle((currentTitle) => currentTitle || 'Assistant');
            }
            resetDraft();
            break;
          }
          case 'error':
            setMessages((previous) => [
              ...previous,
              {
                id: `assistant-error-${Date.now()}`,
                role: 'assistant',
                content: `Error: ${chunk.error}`,
                created_at: new Date().toISOString(),
                isError: true,
              },
            ]);
            resetDraft();
            break;
          default:
            break;
        }
      },
      (error) => {
        setMessages((previous) => [
          ...previous,
          {
            id: `assistant-error-${Date.now()}`,
            role: 'assistant',
            content: `Connection error: ${error.message}`,
            created_at: new Date().toISOString(),
            isError: true,
          },
        ]);
        resetDraft();
      },
      finalizeUnexpectedStreamEnd
    );
  }, [ensureConversation, finalizeUnexpectedStreamEnd, resetDraft, updateDraft]);

  const displayedMessages = useMemo(() => {
    if (!draftMessage) return messages;
    return [...messages, draftMessage];
  }, [draftMessage, messages]);

  const value = useMemo(() => ({
    assistantHealth: healthQuery.data || {
      status: 'loading',
      available: false,
      streaming: true,
      popup_enabled: false,
      model: null,
      detail: null,
    },
    assistantHealthQuery: healthQuery,
    conversationId,
    conversationTitle,
    displayedMessages,
    messages,
    isLoadingConversation,
    isStreaming,
    ensureConversation,
    loadConversation,
    sendMessage,
    startNewConversation,
  }), [
    conversationId,
    conversationTitle,
    displayedMessages,
    ensureConversation,
    healthQuery,
    isLoadingConversation,
    isStreaming,
    loadConversation,
    messages,
    sendMessage,
    startNewConversation,
  ]);

  return (
    <AssistantChatContext.Provider value={value}>
      {children}
    </AssistantChatContext.Provider>
  );
}

export function useAssistantChat() {
  const context = useContext(AssistantChatContext);
  if (!context) {
    throw new Error('useAssistantChat must be used within AssistantChatProvider');
  }
  return context;
}

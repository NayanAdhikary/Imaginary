import React, { createContext, useContext, useState, useCallback } from 'react';
import './Toast.css';

const ToastContext = createContext(null);

export const ToastProvider = ({ children }) => {
  const [toasts, setToasts] = useState([]);

  const addToast = useCallback((message, type = 'info', duration = 3800) => {
    const id = Date.now() + Math.random().toString(36).substring(2, 6);
    setToasts((prev) => [...prev, { id, message, type }]);

    if (duration > 0) {
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, duration);
    }
    return id;
  }, []);

  const removeToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const toast = {
    success: (msg, dur) => addToast(msg, 'success', dur),
    error: (msg, dur) => addToast(msg, 'error', dur),
    warning: (msg, dur) => addToast(msg, 'warning', dur),
    info: (msg, dur) => addToast(msg, 'info', dur),
  };

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className="toast-container" aria-live="polite" aria-atomic="true">
        {toasts.map((t) => (
          <div key={t.id} className={`toast-card toast-${t.type}`} role="alert">
            <div className="toast-icon-wrap">
              {t.type === 'success' && '✅'}
              {t.type === 'error' && '❌'}
              {t.type === 'warning' && '⚠️'}
              {t.type === 'info' && 'ℹ️'}
            </div>
            <div className="toast-message-wrap">
              <span className="toast-message">{t.message}</span>
            </div>
            <button
              type="button"
              className="toast-close-btn"
              onClick={() => removeToast(t.id)}
              aria-label="Close notification"
            >
              ✕
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
};

export const useToast = () => {
  const context = useContext(ToastContext);
  if (!context) {
    // Graceful fallback if used outside provider
    return {
      success: (m) => console.log('Toast (success):', m),
      error: (m) => console.error('Toast (error):', m),
      warning: (m) => console.warn('Toast (warning):', m),
      info: (m) => console.log('Toast (info):', m),
    };
  }
  return context;
};

// Also export a standalone singleton for legacy / non-react contexts
let globalToastHandler = null;
export const setGlobalToastHandler = (handler) => {
  globalToastHandler = handler;
};
export const notify = {
  success: (m, d) => globalToastHandler?.success?.(m, d) || alert(m),
  error: (m, d) => globalToastHandler?.error?.(m, d) || alert(m),
  warning: (m, d) => globalToastHandler?.warning?.(m, d) || alert(m),
  info: (m, d) => globalToastHandler?.info?.(m, d) || alert(m),
};


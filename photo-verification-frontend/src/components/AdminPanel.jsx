import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { apiService } from '../services/api';
import AdminManagement from './AdminManagement.jsx';
import ExamplePhotoManager from './ExamplePhotoManager.jsx';
import { useToast } from './Toast';
import './AdminPanel.css';

const ALLOWED_PAGE_SIZES = [15, 25, 50, 100, 250, 500, 1000, 2500, 5000];

const buildPageNumbers = (current, total) => {
  if (total <= 7) {
    return Array.from({ length: total }, (_, i) => i + 1);
  }
  const pages = new Set([1, 2, current - 1, current, current + 1, total - 1, total]);
  const valid = Array.from(pages)
    .filter(p => p >= 1 && p <= total)
    .sort((a, b) => a - b);

  const result = [];
  for (let i = 0; i < valid.length; i++) {
    if (i > 0 && valid[i] - valid[i - 1] > 1) {
      result.push(`ellipsis-${valid[i - 1]}`);
    }
    result.push(valid[i]);
  }
  return result;
};

const AdminPanel = () => {
  const [searchParams, setSearchParams] = useSearchParams();

  // Derive synchronized pagination & filter state from URL query params
  const parsedPage = parseInt(searchParams.get('page') || '1', 10);
  const currentPage = Number.isFinite(parsedPage) && parsedPage >= 1 ? parsedPage : 1;

  const parsedPerPage = parseInt(searchParams.get('per_page') || '25', 10);
  const perPage = ALLOWED_PAGE_SIZES.includes(parsedPerPage) ? parsedPerPage : 25;

  const appliedSearch = (searchParams.get('search') || '').trim();
  const appliedReferral = (searchParams.get('referral') || '').trim();
  const statusFilter = searchParams.get('status') || '';
  const urlTab = searchParams.get('tab');
  const activeTab = ['users', 'photos', 'admins'].includes(urlTab) ? urlTab : 'users';

  const [users, setUsers] = useState([]);
  const [totalAllUsers, setTotalAllUsers] = useState(0);
  const [pagination, setPagination] = useState({
    page: currentPage,
    per_page: perPage,
    total_items: 0,
    total_pages: 1,
    has_prev: false,
    has_next: false,
  });

  // Immediate controlled text inputs (debounced -> URL/server query)
  const [searchInput, setSearchInput] = useState(appliedSearch);
  const [referralInput, setReferralInput] = useState(appliedReferral);
  const [jumpPageInput, setJumpPageInput] = useState(String(currentPage));

  const [initialLoading, setInitialLoading] = useState(true);
  const [tableLoading, setTableLoading] = useState(false);
  const [error, setError] = useState(null);
  const [lightboxImage, setLightboxImage] = useState(null);

  // Modal states
  const [showRenameModal, setShowRenameModal] = useState(false);
  const [showEditUserModal, setShowEditUserModal] = useState(false);
  const [editUserFormData, setEditUserFormData] = useState({});
  const [editingUserId, setEditingUserId] = useState(null);
  const [selectedUserForRename, setSelectedUserForRename] = useState(null);
  const [userOldPhotos, setUserOldPhotos] = useState([]);
  const [editingPhotoId, setEditingPhotoId] = useState(null);
  const [newPhotoName, setNewPhotoName] = useState('');

  // Metadata Preview Modal States
  const [showMetadataPreviewModal, setShowMetadataPreviewModal] = useState(false);
  const [metadataPreviewData, setMetadataPreviewData] = useState(null);
  const [selectedUserForDownload, setSelectedUserForDownload] = useState(null);
  const [downloadingZip, setDownloadingZip] = useState(false);

  const [isMaster, setIsMaster] = useState(false);
  const [adminRole, setAdminRole] = useState('admin');
  const canDeleteUsers = adminRole !== 'viewer';
  const canSeeDuplicateFaces = (isMaster || adminRole === 'admin') && adminRole !== 'viewer';
  const [showScrollTop, setShowScrollTop] = useState(false);
  const [isStickyStuck, setIsStickyStuck] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const navigate = useNavigate();
  const toast = useToast();
  const sidebarRef = useRef(null);
  const hasLoadedOnceRef = useRef(false);
  const fetchSeqRef = useRef(0);
  const abortControllerRef = useRef(null);
  const searchDebounceRef = useRef(null);
  const referralDebounceRef = useRef(null);

  // Keep controlled inputs synchronized when URL changes via navigation / clear
  useEffect(() => {
    setSearchInput(appliedSearch);
  }, [appliedSearch]);

  useEffect(() => {
    setReferralInput(appliedReferral);
  }, [appliedReferral]);

  useEffect(() => {
    setJumpPageInput(String(currentPage));
  }, [currentPage]);

  const updateUrlParams = useCallback((updates, { resetPage = false, replace = true } = {}) => {
    setSearchParams(prev => {
      const next = new URLSearchParams(prev);
      if (resetPage && updates.page === undefined) {
        next.set('page', '1');
      }
      Object.entries(updates).forEach(([key, val]) => {
        if (val === undefined || val === null || val === '' || (key === 'tab' && val === 'users')) {
          next.delete(key);
        } else {
          next.set(key, String(val));
        }
      });
      if (!next.get('page')) {
        next.set('page', '1');
      }
      return next;
    }, { replace });
  }, [setSearchParams]);

  // Monitor scroll for sticky elevation and "Go to Top" button
  useEffect(() => {
    const handleScroll = () => {
      const y = window.scrollY;
      setIsStickyStuck(y > 50);
      setShowScrollTop(y > 280);
    };
    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  const scrollToTop = () => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const loadUsers = useCallback(async () => {
    const seq = ++fetchSeqRef.current;
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      if (!hasLoadedOnceRef.current) {
        setInitialLoading(true);
      } else {
        setTableLoading(true);
      }

      const effectiveStatus = (!canSeeDuplicateFaces && statusFilter === 'duplicate_faces') ? '' : statusFilter;
      const data = await apiService.getAllUsers({
        page: currentPage,
        per_page: perPage,
        search: appliedSearch,
        referral: appliedReferral,
        status: effectiveStatus,
      }, controller.signal);

      if (seq !== fetchSeqRef.current) return;

      const nextUsers = data.users || [];
      const nextPagination = data.pagination || {
        page: 1,
        per_page: perPage,
        total_items: nextUsers.length,
        total_pages: 1,
        has_prev: false,
        has_next: false,
      };

      setUsers(nextUsers);
      setPagination(nextPagination);
      setTotalAllUsers(data.total_all_users ?? nextPagination.total_items ?? nextUsers.length);
      setError(null);
      hasLoadedOnceRef.current = true;

      if (nextPagination.page && nextPagination.page !== currentPage) {
        updateUrlParams({ page: nextPagination.page }, { replace: true });
      }
    } catch (err) {
      if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || err?.name === 'AbortError') {
        return;
      }
      if (seq !== fetchSeqRef.current) return;
      setError(err.response?.data?.error || 'Failed to load users');
      if (err.response?.status === 401) {
        apiService.adminLogout();
        navigate('/admin/login');
      }
    } finally {
      if (seq === fetchSeqRef.current) {
        setInitialLoading(false);
        setTableLoading(false);
      }
    }
  }, [navigate, currentPage, perPage, appliedSearch, appliedReferral, statusFilter, canSeeDuplicateFaces, updateUrlParams]);

  useEffect(() => {
    const token = sessionStorage.getItem('adminToken');
    if (!token) {
      navigate('/admin/login');
      return;
    }
    const masterFlag = sessionStorage.getItem('isMasterAdmin') === 'true';
    setIsMaster(masterFlag);
    setAdminRole(sessionStorage.getItem('adminRole') || 'admin');

    loadUsers();
  }, [navigate, loadUsers]);

  // Cleanup debounce timers and in-flight requests on unmount
  useEffect(() => {
    return () => {
      if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current);
      if (referralDebounceRef.current) clearTimeout(referralDebounceRef.current);
      if (abortControllerRef.current) abortControllerRef.current.abort();
    };
  }, []);

  const handleSearchInputChange = (e) => {
    const val = e.target.value;
    setSearchInput(val);
    if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current);
    searchDebounceRef.current = setTimeout(() => {
      const trimmed = val.trim();
      if (trimmed !== appliedSearch) {
        updateUrlParams({ search: trimmed }, { resetPage: true });
      }
    }, 300);
  };

  const commitSearchImmediately = (val) => {
    if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current);
    const trimmed = val.trim();
    setSearchInput(trimmed);
    updateUrlParams({ search: trimmed }, { resetPage: true });
  };

  const handleReferralInputChange = (e) => {
    const val = e.target.value;
    setReferralInput(val);
    if (referralDebounceRef.current) clearTimeout(referralDebounceRef.current);
    referralDebounceRef.current = setTimeout(() => {
      const trimmed = val.trim();
      if (trimmed !== appliedReferral) {
        updateUrlParams({ referral: trimmed }, { resetPage: true });
      }
    }, 300);
  };

  const commitReferralImmediately = (val) => {
    if (referralDebounceRef.current) clearTimeout(referralDebounceRef.current);
    const trimmed = val.trim();
    setReferralInput(trimmed);
    updateUrlParams({ referral: trimmed }, { resetPage: true });
  };

  const handleStatusFilterChange = (e) => {
    updateUrlParams({ status: e.target.value }, { resetPage: true });
  };

  const handlePerPageChange = (e) => {
    const nextSize = parseInt(e.target.value, 10) || 25;
    updateUrlParams({ per_page: nextSize }, { resetPage: true });
  };

  const handleResetAllFilters = () => {
    if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current);
    if (referralDebounceRef.current) clearTimeout(referralDebounceRef.current);
    setSearchInput('');
    setReferralInput('');
    updateUrlParams({ search: '', referral: '', status: '', page: 1 });
  };

  const handlePageChange = (targetPage) => {
    const clamped = Math.max(1, Math.min(targetPage, pagination.total_pages || 1));
    if (clamped === currentPage) return;
    updateUrlParams({ page: clamped }, { replace: false });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleJumpPageSubmit = (e) => {
    e.preventDefault();
    const target = parseInt(jumpPageInput, 10);
    if (Number.isFinite(target)) {
      handlePageChange(target);
    }
  };

  const handleLogout = () => {
    apiService.adminLogout();
    navigate('/admin/login');
  };

  const handleDownloadZIPClick = async (userId) => {
    try {
      setSelectedUserForDownload(userId);
      setMetadataPreviewData(null);
      setShowMetadataPreviewModal(true);

      const metadata = await apiService.getUserExportMetadata(userId);

      if (metadata && metadata.historic_capture_dates) {
        Object.keys(metadata.historic_capture_dates).forEach(key => {
          let dateStr = metadata.historic_capture_dates[key];
          if (dateStr && typeof dateStr === 'string') {
            metadata.historic_capture_dates[key] = dateStr.split(' ')[0].replace(/:/g, '-');
          }
        });
      }

      setMetadataPreviewData(metadata);
    } catch (err) {
      toast.error('Failed to fetch user metadata. Ensure you are logged in as admin.');
      setShowMetadataPreviewModal(false);
    }
  };

  const handleMetadataChange = (e, field) => {
    setMetadataPreviewData(prev => ({
      ...prev,
      [field]: e.target.value
    }));
  };

  const handleSaveAndDownloadZIP = async () => {
    try {
      setDownloadingZip(true);
      // Save user metadata (never overwrite EXIF capture dates)
      const { historic_capture_dates, ...userMetadataOnly } = metadataPreviewData || {};
      await apiService.updateUserExportMetadata(selectedUserForDownload, userMetadataOnly);

      // Then download zip
      const blob = await apiService.exportUserData(selectedUserForDownload);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `user_${selectedUserForDownload}_data.zip`);
      document.body.appendChild(link);
      link.click();
      link.parentNode.removeChild(link);

      toast.success('ZIP package generated and downloaded successfully!');
      setShowMetadataPreviewModal(false);
    } catch (err) {
      toast.error('Failed to save metadata or download ZIP.');
    } finally {
      setDownloadingZip(false);
    }
  };

  const handleOpenRenameModal = async (userId) => {
    try {
      setSelectedUserForRename(userId);
      const status = await apiService.getUserStatus(userId);
      const photos = status.old_photo_status?.photos || [];
      photos.forEach(p => {
        if (p.validation_results?.exif_date && typeof p.validation_results.exif_date === 'string') {
          p.validation_results.exif_date = p.validation_results.exif_date.split(' ')[0].replace(/:/g, '-');
        }
      });
      setUserOldPhotos(photos);
      setShowRenameModal(true);
    } catch (err) {
      toast.error('Failed to load user photos.');
    }
  };

  const handleRenamePhoto = async (photoId) => {
    try {
      const updateData = {};
      if (newPhotoName) updateData.custom_filename = newPhotoName;

      await apiService.renamePhoto(photoId, updateData);
      setEditingPhotoId(null);
      toast.success('Photo details updated successfully');
      // Refresh the modal data
      const status = await apiService.getUserStatus(selectedUserForRename);
      setUserOldPhotos(status.old_photo_status?.photos || []);
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to rename photo');
    }
  };

  const handleDeletePhoto = async (photoId) => {
    if (!window.confirm("Are you sure you want to delete this photo?")) return;
    try {
      await apiService.deletePhoto(photoId);
      toast.success('Photo deleted successfully');
      // Refresh the modal data to show updated filenames based on backend re-indexing
      const status = await apiService.getUserStatus(selectedUserForRename);
      setUserOldPhotos(status.old_photo_status?.photos || []);
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to delete photo');
    }
  };

  const handleOpenEditUserModal = (user) => {
    setEditingUserId(user.id);
    setEditUserFormData({
      name: user.name,
      email: user.email,
      mobile_no: user.mobile_no,
      dob: user.dob,
      android_version: user.android_version,
      country: user.country || '',
      gender: user.gender 
        ? (user.gender.toLowerCase() === 'boy' ? 'Male' 
           : user.gender.toLowerCase() === 'girl' ? 'Female' 
           : user.gender) 
        : '',
      ethnicity: user.ethnicity || '',
      referral_by: user.referral_by || ''
    });
    setShowEditUserModal(true);
  };

  const handleEditUserChange = (e) => {
    const { name, value } = e.target;
    setEditUserFormData(prev => ({ ...prev, [name]: value }));
  };

  const handleEditUserSubmit = async (e) => {
    e.preventDefault();
    try {
      await apiService.updateUserProfile(editingUserId, editUserFormData);
      setShowEditUserModal(false);
      toast.success('Candidate profile updated successfully');
      loadUsers(); // Refresh the list
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to update user profile.');
    }
  };

  const [selectedUserIds, setSelectedUserIds] = useState([]);
  const [bulkDeleting, setBulkDeleting] = useState(false);

  const handleSelectUser = (userId) => {
    setSelectedUserIds(prev =>
      prev.includes(userId) ? prev.filter(id => id !== userId) : [...prev, userId]
    );
  };

  const handleSelectAllUsers = (visibleUsers) => {
    const visibleIds = visibleUsers.map(u => u.id);
    const allSelected = visibleIds.length > 0 && visibleIds.every(id => selectedUserIds.includes(id));
    if (allSelected) {
      setSelectedUserIds(prev => prev.filter(id => !visibleIds.includes(id)));
    } else {
      setSelectedUserIds(prev => Array.from(new Set([...prev, ...visibleIds])));
    }
  };

  const handleBulkDelete = async () => {
    if (selectedUserIds.length === 0) return;
    const confirmMsg = `Are you sure you want to delete ${selectedUserIds.length} selected user(s) and all their photos? This action cannot be undone.`;
    if (!window.confirm(confirmMsg)) return;

    try {
      setBulkDeleting(true);
      const res = await apiService.bulkDeleteUsers(selectedUserIds);
      toast.success(res.message || 'Users deleted successfully.');
      setSelectedUserIds([]);
      loadUsers();
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to delete selected users.');
    } finally {
      setBulkDeleting(false);
    }
  };

  const formatDate = (dateString) => {
    if (!dateString) return 'N/A';
    const d = new Date(dateString);
    if (isNaN(d.getTime())) return dateString;
    return (
      <div style={{ lineHeight: 1.25, whiteSpace: 'nowrap' }}>
        <div>{d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })}</div>
        <div style={{ fontSize: '0.75rem', color: '#64748b' }}>{d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}</div>
      </div>
    );
  };

  if (initialLoading) {
    return (
      <div className="admin-container">
        <div className="loading-overlay">
          <div className="loading-spinner"></div>
          <p>Loading users...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="admin-layout">
      {/* Hamburger toggle — visible only on mobile */}
      <button
        className="sidebar-toggle-btn"
        onClick={() => setSidebarOpen(o => !o)}
        aria-label="Toggle menu"
      >
        {sidebarOpen ? '✕' : '☰'}
      </button>

      {/* Overlay — closes sidebar when tapped on mobile */}
      <div
        className={`sidebar-overlay${sidebarOpen ? ' visible' : ''}`}
        onClick={() => setSidebarOpen(false)}
      />

      {/* Sidebar */}
      <aside ref={sidebarRef} className={`admin-sidebar${sidebarOpen ? ' open' : ''}`}>
        <div className="admin-sidebar-brand">
          <h2>🛡️ Admin Panel</h2>
          <p>Welcome, {sessionStorage.getItem('adminUsername') || 'Admin'}</p>
        </div>

        <nav className="admin-sidebar-nav">
          <button
            className={`sidebar-nav-btn${activeTab === 'users' ? ' active' : ''}`}
            onClick={() => { updateUrlParams({ tab: 'users' }); setSidebarOpen(false); }}
          >
            <span className="nav-icon">👥</span> All Registered Users
          </button>
          <button
            className={`sidebar-nav-btn${activeTab === 'photos' ? ' active' : ''}`}
            onClick={() => { updateUrlParams({ tab: 'photos' }); setSidebarOpen(false); }}
          >
            <span className="nav-icon">📸</span> {adminRole === 'viewer' ? 'View Example Photos' : 'Manage Example Photos'}
          </button>
          {isMaster && (
            <button
              className={`sidebar-nav-btn${activeTab === 'admins' ? ' active' : ''}`}
              onClick={() => { updateUrlParams({ tab: 'admins' }); setSidebarOpen(false); }}
            >
              <span className="nav-icon">🛡️</span> Manage Admins
            </button>
          )}
        </nav>

        <button onClick={handleLogout} className="sidebar-logout-btn">
          <span className="nav-icon">🚪</span> Logout
        </button>
      </aside>

      {/* Main Content */}
      <main className="admin-main-content">
        <div className="admin-main-header">
          <h2>
            {activeTab === 'users'  && 'All Registered Users'}
            {activeTab === 'photos' && 'Manage Example Photos'}
            {activeTab === 'admins' && 'Manage Administrator Accounts'}
          </h2>
        </div>

        {activeTab === 'admins' && isMaster && <AdminManagement />}
        {activeTab === 'photos' && <ExamplePhotoManager isReadOnly={adminRole === 'viewer'} />}

        {activeTab === 'users' && (
          <>
            <div className={`admin-search-container${isStickyStuck ? ' is-sticky-active' : ''}`}>
              <div className="admin-users-header-row" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '0.5rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem', flexWrap: 'wrap' }}>
                  <h3 className="section-title" style={{ margin: 0 }}>All Registered Users</h3>
                  <span className="users-count-badge" style={{ background: '#eff6ff', color: '#2563eb', fontWeight: 800, fontSize: '0.8rem', padding: '0.2rem 0.65rem', borderRadius: '999px', border: '1px solid #bfdbfe' }}>
                    {totalAllUsers} Users Total
                  </span>
                  {tableLoading && (
                    <span className="admin-syncing-badge">
                      <span className="admin-sync-dot"></span> Syncing...
                    </span>
                  )}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                  {/* Quick Pagination inside sticky bar */}
                  <div className="sticky-quick-pagination" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem', background: '#f8fafc', padding: '0.2rem 0.5rem', borderRadius: '8px', border: '1px solid #e2e8f0' }}>
                    <label className="per-page-label" style={{ margin: 0 }}>
                      <span style={{ fontSize: '0.78rem', color: '#64748b' }}>Per page:</span>
                      <select
                        value={perPage}
                        onChange={handlePerPageChange}
                        className="per-page-select"
                        disabled={tableLoading}
                        style={{ padding: '0.2rem 0.4rem', fontSize: '0.8rem' }}
                      >
                        {ALLOWED_PAGE_SIZES.map(sz => (
                          <option key={sz} value={sz}>{sz}</option>
                        ))}
                      </select>
                    </label>
                    <span className="page-indicator-pill" style={{ padding: '0.2rem 0.5rem', fontSize: '0.78rem' }}>
                      Page <strong>{pagination.page || currentPage}</strong> / {pagination.total_pages || 1}
                    </span>
                    <button
                      type="button"
                      className="page-nav-btn"
                      onClick={() => handlePageChange((pagination.page || currentPage) - 1)}
                      disabled={!pagination.has_prev || tableLoading}
                      title="Previous page"
                      style={{ padding: '0.2rem 0.5rem', fontSize: '0.78rem' }}
                    >
                      ‹
                    </button>
                    <button
                      type="button"
                      className="page-nav-btn"
                      onClick={() => handlePageChange((pagination.page || currentPage) + 1)}
                      disabled={!pagination.has_next || tableLoading}
                      title="Next page"
                      style={{ padding: '0.2rem 0.5rem', fontSize: '0.78rem' }}
                    >
                      ›
                    </button>
                  </div>

                  {(appliedSearch || appliedReferral || statusFilter || searchInput.trim() || referralInput.trim()) && (
                    <button
                      type="button"
                      onClick={handleResetAllFilters}
                      className="admin-clear-filters-btn"
                      title="Clear all search & status filters"
                    >
                      ✕ Clear Filters
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={loadUsers}
                    disabled={tableLoading}
                    className="admin-refresh-btn"
                    title="Refresh user list"
                    style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem', background: '#ffffff', border: '1px solid #cbd5e1', color: '#334155', fontWeight: 700, fontSize: '0.85rem', padding: '0.35rem 0.75rem', borderRadius: '8px', cursor: tableLoading ? 'wait' : 'pointer', transition: 'all 0.2s' }}
                  >
                    🔄 Refresh
                  </button>
                </div>
              </div>

              <div className="search-filter-group" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '0.75rem' }}>
                {/* Search by Name / ID / Email */}
                <div className="search-wrapper">
                  <span className="search-icon">👤</span>
                  <input
                    type="text"
                    className="referral-search-input"
                    placeholder={adminRole === 'viewer' ? 'Search name or ID (#123)...' : 'Search name, ID, email...'}
                    value={searchInput}
                    onChange={handleSearchInputChange}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        commitSearchImmediately(searchInput);
                      }
                    }}
                  />
                  {searchInput && (
                    <button
                      type="button"
                      onClick={() => commitSearchImmediately('')}
                      aria-label="Clear search"
                      style={{ position: 'absolute', right: '10px', top: '50%', transform: 'translateY(-50%)', background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', fontWeight: 800, fontSize: '0.9rem' }}
                    >
                      ✕
                    </button>
                  )}
                </div>

                {/* Filter by Referral */}
                <div className="search-wrapper">
                  <span className="search-icon">🏷️</span>
                  <input
                    type="text"
                    className="referral-search-input"
                    placeholder="Filter by Referral..."
                    value={referralInput}
                    onChange={handleReferralInputChange}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        commitReferralImmediately(referralInput);
                      }
                    }}
                  />
                  {referralInput && (
                    <button
                      type="button"
                      onClick={() => commitReferralImmediately('')}
                      aria-label="Clear referral filter"
                      style={{ position: 'absolute', right: '10px', top: '50%', transform: 'translateY(-50%)', background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', fontWeight: 800, fontSize: '0.9rem' }}
                    >
                      ✕
                    </button>
                  )}
                </div>

                {/* Status Dropdown */}
                <select
                  value={statusFilter}
                  onChange={handleStatusFilterChange}
                  className="status-filter-select"
                >
                  <option value="">All Verification Statuses</option>
                  <option value="pending">⏳ Pending Verification</option>
                  <option value="approved">✅ Approved</option>
                  {canSeeDuplicateFaces && (
                    <option value="duplicate_faces">👤 Duplicate Faces Only</option>
                  )}
                </select>
              </div>
            </div>

            {error && <div className="error-message">{error}</div>}

            {(() => {
              const allVisibleSelected = users.length > 0 && users.every(u => selectedUserIds.includes(u.id));
              const totalItems = pagination.total_items || 0;
              const totalPages = pagination.total_pages || 1;
              const safePage = pagination.page || currentPage;
              const startRow = totalItems === 0 ? 0 : (safePage - 1) * perPage + 1;
              const endRow = Math.min(safePage * perPage, totalItems);
              const isFiltered = Boolean(appliedSearch || appliedReferral || statusFilter);
              const pageNumbers = buildPageNumbers(safePage, totalPages);

              return (
                <>
                  {/* Top Synchronized Summary Bar */}
                  <div className="admin-pagination-summary-bar">
                    <div className="pagination-summary-text">
                      {totalItems === 0 ? (
                        <span>Showing 0 matching users{isFiltered ? ` (filtered from ${totalAllUsers} total)` : ''}</span>
                      ) : (
                        <span>
                          Showing <strong>{startRow}–{endRow}</strong> of <strong>{totalItems}</strong>{' '}
                          {isFiltered ? `matching users (of ${totalAllUsers} total)` : 'users'}
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: '0.8rem', color: '#64748b' }}>
                      Tip: Use the sticky search bar above to filter candidates anytime
                    </div>
                  </div>

                  {canDeleteUsers && (
                    <div className="bulk-actions-toolbar">
                      <div className="bulk-actions-left">
                        <label className="bulk-select-all-label">
                          <input
                            type="checkbox"
                            checked={allVisibleSelected}
                            onChange={() => handleSelectAllUsers(users)}
                            className="bulk-checkbox"
                          />
                          <span>Select Page ({selectedUserIds.length} selected)</span>
                        </label>
                        {selectedUserIds.length > 0 && (
                          <button
                            type="button"
                            onClick={() => setSelectedUserIds([])}
                            className="bulk-clear-btn"
                          >
                            Clear Selection
                          </button>
                        )}
                      </div>
                      {selectedUserIds.length > 0 && (
                        <button
                          type="button"
                          onClick={handleBulkDelete}
                          disabled={bulkDeleting}
                          className="bulk-delete-btn"
                        >
                          🗑️ {bulkDeleting ? 'Deleting...' : `Delete Selected (${selectedUserIds.length})`}
                        </button>
                      )}
                    </div>
                  )}

                  <div className={`users-table-container${tableLoading ? ' is-loading' : ''}`}>
                    <table className="users-table">
                      <thead>
                        <tr>
                          {canDeleteUsers && (
                            <th className="th-select">
                              <input
                                type="checkbox"
                                checked={allVisibleSelected}
                                onChange={() => handleSelectAllUsers(users)}
                                style={{ width: '17px', height: '17px', cursor: 'pointer', accentColor: '#ef4444' }}
                                title="Select / Deselect current page"
                              />
                            </th>
                          )}
                          <th className="th-id">ID</th>
                          <th>Name</th>
                          {canSeeDuplicateFaces && <th>Duplicate Face</th>}
                          {adminRole !== 'viewer' && <th>Email</th>}
                          <th>Referral</th>
                          <th>Android Ver.</th>
                          <th>Status</th>
                          <th>Photos Uploaded</th>
                          <th>Registration Date</th>
                          <th className="th-actions">Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {users.length === 0 ? (
                          <tr>
                            <td colSpan={canDeleteUsers ? (canSeeDuplicateFaces ? 11 : 10) : (adminRole !== 'viewer' ? (canSeeDuplicateFaces ? 10 : 9) : 8)} className="empty-state">
                              {tableLoading ? 'Loading users...' : (isFiltered ? 'No users match your search or filter criteria.' : 'No users found.')}
                            </td>
                          </tr>
                        ) : (
                          users.map(user => (
                            <tr key={user.id} style={{ background: selectedUserIds.includes(user.id) ? '#fef2f2' : undefined }}>
                              {canDeleteUsers && (
                                <td data-label="Select" className="user-select-cell">
                                  <input
                                    type="checkbox"
                                    checked={selectedUserIds.includes(user.id)}
                                    onChange={() => handleSelectUser(user.id)}
                                    className="row-checkbox"
                                  />
                                </td>
                              )}
                              <td data-label="ID" className="user-id-cell">
                                <span
                                  className="user-id-badge"
                                  style={{ cursor: 'pointer' }}
                                  title="Open Candidate Dashboard"
                                  onClick={() => window.open(`/dashboard/${user.id}`, '_blank')}
                                >
                                  #{user.id}
                                </span>
                              </td>
                              <td
                                data-label="Name"
                                style={{ fontWeight: 600, cursor: 'pointer', color: '#2563eb' }}
                                title="Open Candidate Dashboard"
                                onClick={() => window.open(`/dashboard/${user.id}`, '_blank')}
                              >
                                {user.name}
                              </td>
                              {canSeeDuplicateFaces && (
                                <td data-label="Duplicate Face">
                                  {Array.isArray(user.duplicate_faces) && user.duplicate_faces.length > 0 ? (
                                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                                      {user.duplicate_faces.slice(0, 4).map(match => {
                                        const pct = match.similarity_pct ?? match.confidence_pct ?? Math.round((match.similarity || 0) * 100);
                                        return (
                                          <span
                                            key={match.user_id}
                                            onClick={() => window.open(`/dashboard/${match.user_id}`, '_blank')}
                                            title={`Similar face to User #${match.user_id} (${match.name}) — ${pct}% cosine similarity. Click to open profile.`}
                                            style={{
                                              background: '#fee2e2',
                                              color: '#b91c1c',
                                              border: '1px solid #fca5a5',
                                              padding: '2px 6px',
                                              borderRadius: '4px',
                                              fontSize: '0.72rem',
                                              fontWeight: 700,
                                              cursor: 'pointer',
                                              whiteSpace: 'nowrap'
                                            }}
                                          >
                                            👤 #{match.user_id} ({pct}%)
                                          </span>
                                        );
                                      })}
                                      {user.duplicate_faces.length > 4 && (
                                        <span
                                          title={user.duplicate_faces.slice(4).map(m => `#${m.user_id} (${m.name})`).join(', ')}
                                          style={{ fontSize: '0.72rem', color: '#b91c1c', fontWeight: 700 }}
                                        >
                                          +{user.duplicate_faces.length - 4} more
                                        </span>
                                      )}
                                    </div>
                                  ) : (
                                    <span style={{ color: '#94a3b8', fontSize: '0.8rem' }}>—</span>
                                  )}
                                </td>
                              )}
                              {adminRole !== 'viewer' && <td data-label="Email">{user.email}</td>}
                              <td data-label="Referral">{user.referral_by || 'N/A'}</td>
                              <td data-label="Android Ver.">{user.android_version || 'N/A'}</td>
                        <td data-label="Status">
                          {user.is_approved ? (
                            <span className="badge badge-valid">✅ Approved</span>
                          ) : (
                            <span className="badge badge-pending">⏳ Pending</span>
                          )}
                        </td>
                        <td data-label="Photos" style={{ cursor: 'pointer' }} onClick={() => window.open(`/dashboard/${user.id}`, '_blank')} title="Click to View Candidate Photos">
                          <div className="photo-stats">
                            <span title="Old Photo" className={user.stats.old_photos > 0 ? 'stat-ok' : 'stat-missing'}>
                              O: {user.stats.old_photos}
                            </span>
                            <span title="Present Photos" className={user.stats.present_photos >= 6 ? 'stat-ok' : 'stat-missing'}>
                              P: {user.stats.present_photos}
                            </span>
                            <span title="Variation B (Poses)" className="stat-neutral">
                              B: {user.stats.post_b_photos}
                            </span>
                            {user.stats.ai_photos_count > 0 && (
                              <span
                                title={`${user.stats.ai_photos_count} photo(s) flagged as AI generated`}
                                style={{ background: '#fee2e2', color: '#dc2626', fontWeight: 700, border: '1px solid #fca5a5', padding: '0.12rem 0.45rem', borderRadius: '4px', fontSize: '0.72rem', display: 'inline-flex', alignItems: 'center', gap: '3px' }}
                              >
                                🤖 {user.stats.ai_photos_count} AI
                              </span>
                            )}
                          </div>
                        </td>
                        <td data-label="Date Joined">{formatDate(user.created_at)}</td>
                        <td data-label="Actions" className="user-actions-cell">
                          <div className="action-buttons-group">
                            <button
                              className="action-icon-btn"
                              title="Manage Photos"
                              onClick={() => window.open(`/dashboard/${user.id}`, '_blank')}
                            >
                              🖼️ Manage Photos
                            </button>
                            {adminRole !== 'viewer' && (
                              <button
                                className="action-icon-btn"
                                title="Upload / Capture Photos (Selfies & Poses)"
                                style={{ background: '#10b981', color: '#ffffff' }}
                                onClick={() => window.open(`/upload/${user.id}`, '_blank')}
                              >
                                📤 Upload / Capture
                              </button>
                            )}
                            {adminRole !== 'viewer' && (
                              <>
                                <button
                                  className="action-icon-btn"
                                  title="Edit Metadata"
                                  style={{ background: '#f59e0b' }}
                                  onClick={() => handleOpenEditUserModal(user)}
                                >
                                  ✏️ Edit Metadata
                                </button>
                                <button
                                  className="action-icon-btn"
                                  title="Download ZIP"
                                  style={{ background: '#3b82f6' }}
                                  onClick={() => handleDownloadZIPClick(user.id)}
                                >
                                  📥 Download ZIP
                                </button>
                                {user.stats.old_photos > 0 && (
                                  <button
                                    className="action-icon-btn"
                                    title="Edit Historic Dates"
                                    style={{ background: '#64748b' }}
                                    onClick={() => handleOpenRenameModal(user.id)}
                                  >
                                    📅 Edit Historic Dates
                                  </button>
                                )}
                              </>
                            )}
                            {canDeleteUsers && (
                              <button
                                className="action-icon-btn"
                                title="Delete User"
                                style={{ background: '#ef4444' }}
                                onClick={async () => {
                                  if (window.confirm('Are you sure you want to delete this user and all their photos? This action cannot be undone.')) {
                                    try {
                                      await apiService.deleteUser(user.id);
                                      setSelectedUserIds(prev => prev.filter(id => id !== user.id));
                                      loadUsers();
                                    } catch (err) {
                                      toast.error(err.response?.data?.error || 'Failed to delete user');
                                    }
                                  }
                                }}
                              >
                                🗑️ Delete User
                              </button>
                            )}
                            {user.is_approved && adminRole !== 'viewer' && (
                              <button
                                className="action-icon-btn"
                                title="Undo Approval"
                                style={{ background: '#f97316' }}
                                onClick={async () => {
                                  if (window.confirm('Are you sure you want to undo approval for this user? They will be allowed to re-upload photos.')) {
                                    try {
                                      await apiService.undoApproveUser(user.id);
                                      loadUsers();
                                    } catch (err) {
                                      toast.error(err.response?.data?.error || 'Failed to undo approval');
                                    }
                                  }
                                }}
                              >
                                ↩️ Undo Approval
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
                    </table>
                  </div>

                  {/* Full Bottom Pagination Bar */}
                  <div className="admin-pagination-bar">
                    <div className="pagination-info-left">
                      <span>
                        Page <strong>{safePage}</strong> of <strong>{totalPages}</strong> ({totalItems} total {isFiltered ? 'matching ' : ''}users)
                      </span>
                    </div>

                    <div className="pagination-controls-center">
                      <button
                        type="button"
                        className="page-btn"
                        onClick={() => handlePageChange(1)}
                        disabled={!pagination.has_prev || tableLoading}
                        title="First page"
                      >
                        « First
                      </button>
                      <button
                        type="button"
                        className="page-btn"
                        onClick={() => handlePageChange(safePage - 1)}
                        disabled={!pagination.has_prev || tableLoading}
                        title="Previous page"
                      >
                        ‹ Prev
                      </button>

                      <div className="page-numbers-group">
                        {pageNumbers.map(item =>
                          typeof item === 'string' ? (
                            <span key={item} className="page-ellipsis">…</span>
                          ) : (
                            <button
                              key={item}
                              type="button"
                              className={`page-num-btn${item === safePage ? ' active' : ''}`}
                              onClick={() => handlePageChange(item)}
                              disabled={tableLoading}
                            >
                              {item}
                            </button>
                          )
                        )}
                      </div>

                      <button
                        type="button"
                        className="page-btn"
                        onClick={() => handlePageChange(safePage + 1)}
                        disabled={!pagination.has_next || tableLoading}
                        title="Next page"
                      >
                        Next ›
                      </button>
                      <button
                        type="button"
                        className="page-btn"
                        onClick={() => handlePageChange(totalPages)}
                        disabled={!pagination.has_next || tableLoading}
                        title="Last page"
                      >
                        Last »
                      </button>
                    </div>

                    <form onSubmit={handleJumpPageSubmit} className="pagination-jump-form">
                      <label htmlFor="admin-jump-page">Go to:</label>
                      <input
                        id="admin-jump-page"
                        type="number"
                        min={1}
                        max={totalPages}
                        value={jumpPageInput}
                        onChange={(e) => setJumpPageInput(e.target.value)}
                        className="pagination-jump-input"
                        disabled={tableLoading}
                      />
                      <button type="submit" className="pagination-jump-btn" disabled={tableLoading}>
                        Go
                      </button>
                    </form>
                  </div>
                </>
              );
            })()}
          </>
        )}

        {/* Rename Photos Modal */}
        {showRenameModal && (
          <div className="modal-overlay" onClick={() => setShowRenameModal(false)}>
            <div className="modal-content" onClick={e => e.stopPropagation()}>
              <div className="modal-header">
                <h3>Rename Old Photos</h3>
                <button className="modal-close-btn" onClick={() => setShowRenameModal(false)}>&times;</button>
              </div>
              {userOldPhotos.length === 0 ? (
                <p>No old photos found.</p>
              ) : (
                userOldPhotos.map((photo, index) => (
                  <div key={photo.id} style={{ marginBottom: '1rem', padding: '1rem', border: '1px solid #e2e8f0', borderRadius: '4px' }}>
                    <div style={{ position: 'relative', width: '100%', marginBottom: '0.5rem' }}>
                      {(photo.validation_results?.is_ai_generated || (photo.validation_results?.ai_confidence && photo.validation_results.ai_confidence >= 50)) && (
                        <div
                          className={`ai-confidence-badge ${(photo.validation_results?.ai_confidence || 0) >= 75 ? 'ai-high' : 'ai-moderate'}`}
                          style={{ position: 'absolute', top: '8px', left: '8px', zIndex: 10 }}
                          title={photo.validation_results?.ai_signals ? `AI Signals: ${photo.validation_results.ai_signals.join(', ')}` : 'AI Generated Photo'}
                        >
                          🤖 AI: {photo.validation_results.ai_confidence}% Sure
                        </div>
                      )}
                      {canSeeDuplicateFaces && (() => {
                        const dm = photo.validation_results?.duplicate_match;
                        const appMatch = photo.validation_results?.approved_duplicate_match;
                        const matchedUid = dm?.original_user_id || appMatch?.matched_user_id;
                        const isCross = (dm && !dm.is_same_user) || Boolean(appMatch);
                        if (!matchedUid || !isCross) return null;
                        return (
                          <div
                            style={{
                              position: 'absolute',
                              top: '8px',
                              right: '8px',
                              zIndex: 10,
                              background: '#dc2626',
                              color: '#ffffff',
                              padding: '3px 8px',
                              borderRadius: '4px',
                              fontSize: '0.72rem',
                              fontWeight: '700',
                              boxShadow: '0 2px 4px rgba(0,0,0,0.25)'
                            }}
                            title={`Duplicate of User #${matchedUid}`}
                          >
                            ⚠️ Duplicate of User #{matchedUid}
                          </div>
                        );
                      })()}
                      <img src={apiService.getPhotoUrl(photo.url || photo.id)} alt="old" style={{ width: '100%', maxHeight: '150px', objectFit: 'contain', cursor: 'pointer', display: 'block' }} onClick={() => setLightboxImage(apiService.getPhotoUrl(photo.url || photo.id))} />
                    </div>
                    {canSeeDuplicateFaces && (() => {
                      const dm = photo.validation_results?.duplicate_match;
                      const appMatch = photo.validation_results?.approved_duplicate_match;
                      const matchedUid = dm?.original_user_id || appMatch?.matched_user_id;
                      const isCross = (dm && !dm.is_same_user) || Boolean(appMatch);
                      if (!matchedUid || !isCross) return null;
                      return (
                        <div style={{ width: '100%', background: '#fef2f2', border: '1px solid #fecaca', borderRadius: '4px', padding: '4px 8px', marginBottom: '0.5rem' }}>
                          <div style={{ fontSize: '0.75rem', color: '#991b1b', fontWeight: 'bold' }}>
                            ⚠️ Duplicate of User #{matchedUid} {appMatch?.matched_user_name ? `(${appMatch.matched_user_name})` : ''}
                          </div>
                          <div style={{ fontSize: '0.68rem', color: '#b91c1c' }}>
                            Type: {dm?.match_type || appMatch?.match_type || 'Visual Match'} {appMatch?.matched_filename ? `| Photo: ${appMatch.matched_filename}` : ''}
                          </div>
                        </div>
                      );
                    })()}
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                      <h5 style={{ margin: 0 }}>{photo.custom_filename || `Old Photo ${index + 1}`}</h5>
                      <span style={{ fontSize: '0.75rem', color: '#64748b' }}>
                        Capture Date: {
                          photo.validation_results?.rejection_reasons?.some(r => typeof r === 'string' && (r.toLowerCase().includes('missing actual date') || r.toLowerCase().includes('missing exif') || r.toLowerCase().includes('no digital exif') || r.toLowerCase().includes('exif date is missing') || r.toLowerCase().includes('missing camera make/model')))
                            || (('camera_make' in (photo.validation_results || {}) || 'camera_model' in (photo.validation_results || {})) && !photo.validation_results?.camera_make && !photo.validation_results?.camera_model)
                            || !photo.validation_results?.exif_date
                            || photo.validation_results?.metadata_status === 'metadata_missing'
                            || photo.validation_results?.metadata_status === 'missing'
                            ? 'EXIF Not Found'
                            : (photo.validation_results?.exif_date || 'EXIF Not Found')
                        }
                      </span>
                      <button onClick={() => {
                        setEditingPhotoId(photo.id);
                        setNewPhotoName(photo.custom_filename || `historic_${index + 1}.jpg`);
                      }} style={{ fontSize: '0.7rem', padding: '0.2rem 0.5rem', background: '#e2e8f0', color: '#1e293b', border: '1px solid #cbd5e1', borderRadius: '4px', cursor: 'pointer' }}>✎ Edit</button>
                      <button onClick={() => handleDeletePhoto(photo.id)} style={{ fontSize: '0.7rem', padding: '0.2rem 0.5rem', background: '#ef4444', color: 'white', border: 'none', borderRadius: '4px', cursor: 'pointer' }}>🗑️ Delete</button>
                    </div>
                    {editingPhotoId === photo.id && (
                      <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.5rem', alignItems: 'center', flexWrap: 'wrap' }}>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.2rem', flex: 1, minWidth: '140px' }}>
                          <label style={{ fontSize: '0.7rem', color: '#64748b' }}>Filename</label>
                          <input
                            type="text"
                            value={newPhotoName}
                            onChange={(e) => setNewPhotoName(e.target.value)}
                            style={{ padding: '0.2rem 0.4rem', fontSize: '0.8rem', border: '1px solid #cbd5e1', borderRadius: '4px', width: '100%', boxSizing: 'border-box' }}
                          />
                        </div>
                        <div style={{ display: 'flex', gap: '0.5rem', paddingTop: '1rem' }}>
                          <button onClick={() => handleRenamePhoto(photo.id)} style={{ fontSize: '0.8rem', padding: '0.4rem 0.8rem', background: '#3b82f6', color: 'white', border: 'none', borderRadius: '4px', cursor: 'pointer' }}>Save</button>
                          <button onClick={() => setEditingPhotoId(null)} style={{ fontSize: '0.8rem', padding: '0.4rem 0.8rem', background: '#cbd5e1', border: 'none', borderRadius: '4px', cursor: 'pointer' }}>Cancel</button>
                        </div>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {/* Edit User Modal */}
        {showEditUserModal && (
          <div className="modal-overlay" onClick={() => setShowEditUserModal(false)}>
            <div className="modal-content" onClick={e => e.stopPropagation()}>
              <div className="modal-header">
                <h3>Edit User Metadata</h3>
                <button className="modal-close-btn" onClick={() => setShowEditUserModal(false)}>&times;</button>
              </div>
              <form onSubmit={handleEditUserSubmit} className="registration-form">
                <div className="form-group" style={{ marginBottom: '1rem' }}>
                  <label>Name:</label>
                  <input type="text" name="name" value={editUserFormData.name || ''} onChange={handleEditUserChange} required style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                </div>
                <div className="form-group" style={{ marginBottom: '1rem' }}>
                  <label>Email:</label>
                  <input type="email" name="email" value={editUserFormData.email || ''} onChange={handleEditUserChange} required style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                </div>
                <div className="form-group" style={{ marginBottom: '1rem' }}>
                  <label>Mobile Number:</label>
                  <input type="tel" name="mobile_no" value={editUserFormData.mobile_no || ''} onChange={handleEditUserChange} required style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                </div>
                <div className="form-group" style={{ marginBottom: '1rem' }}>
                  <label>Date of Birth:</label>
                  <input type="date" name="dob" value={editUserFormData.dob || ''} onChange={handleEditUserChange} required style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                </div>
                <div className="form-group" style={{ marginBottom: '1rem' }}>
                  <label>Android Version:</label>
                  <input type="text" name="android_version" value={editUserFormData.android_version || ''} onChange={handleEditUserChange} required style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                </div>
                <div className="form-group" style={{ marginBottom: '1rem' }}>
                  <label>Country:</label>
                  <input type="text" name="country" value={editUserFormData.country || ''} onChange={handleEditUserChange} required style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                </div>
                <div className="form-group" style={{ marginBottom: '1rem' }}>
                  <label>Gender:</label>
                  <select name="gender" value={editUserFormData.gender || ''} onChange={handleEditUserChange} required style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }}>
                    <option value="">Select</option>
                    <option value="MALE">MALE</option>
                    <option value="FEMALE">FEMALE</option>
                    <option value="OTHER">OTHER</option>
                  </select>
                </div>
                <div className="form-group" style={{ marginBottom: '1rem' }}>
                  <label>Ethnicity:</label>
                  <input type="text" name="ethnicity" value={editUserFormData.ethnicity || ''} onChange={handleEditUserChange} required style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                </div>
                <div className="form-group" style={{ marginBottom: '1rem' }}>
                  <label>Referral Name:</label>
                  <input type="text" name="referral_by" value={editUserFormData.referral_by || ''} onChange={handleEditUserChange} style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                </div>
                <div className="modal-actions">
                  <button type="submit" className="upload-btn" style={{ background: '#10b981', color: 'white', padding: '0.5rem 1rem', border: 'none', borderRadius: '4px', cursor: 'pointer' }}>Save Changes</button>
                  <button type="button" onClick={() => setShowEditUserModal(false)} className="delete-btn" style={{ background: '#ef4444', color: 'white', padding: '0.5rem 1rem', border: 'none', borderRadius: '4px', cursor: 'pointer' }}>Cancel</button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Metadata Preview / ZIP Modal */}
        {showMetadataPreviewModal && (
          <div className="modal-overlay" onClick={() => setShowMetadataPreviewModal(false)}>
            <div className="modal-content modal-content-lg" onClick={e => e.stopPropagation()}>
              <div className="modal-header">
                <h3>Review &amp; Edit ZIP Metadata</h3>
                <button className="modal-close-btn" onClick={() => setShowMetadataPreviewModal(false)}>&times;</button>
              </div>

              {!metadataPreviewData ? (
                <p>Loading metadata...</p>
              ) : (
                <div className="registration-form">
                  <p style={{ marginBottom: '1rem', color: '#64748b', fontSize: '0.9rem' }}>
                    Please verify or edit the metadata below before downloading the ZIP file. Changes will be saved permanently.
                  </p>
                  <div className="form-group" style={{ marginBottom: '1rem' }}>
                    <label>Country:</label>
                    <input type="text" value={metadataPreviewData.country || ''} onChange={(e) => handleMetadataChange(e, 'country')} style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                  </div>
                  <div className="form-group" style={{ marginBottom: '1rem' }}>
                    <label>Date of Birth (YYYY-MM):</label>
                    <input type="text" value={metadataPreviewData.date_of_birth || ''} onChange={(e) => handleMetadataChange(e, 'date_of_birth')} style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                  </div>
                  <div className="form-group" style={{ marginBottom: '1rem' }}>
                    <label>Gender:</label>
                    <select value={metadataPreviewData.gender || ''} onChange={(e) => handleMetadataChange(e, 'gender')} style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }}>
                      <option value="">Select</option>
                      <option value="MALE">MALE</option>
                      <option value="FEMALE">FEMALE</option>
                      <option value="OTHER">OTHER</option>
                    </select>
                  </div>
                  <div className="form-group" style={{ marginBottom: '1rem' }}>
                    <label>Ethnicity:</label>
                    <input type="text" value={metadataPreviewData.ethnicity || ''} onChange={(e) => handleMetadataChange(e, 'ethnicity')} style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                  </div>
                  <div className="form-group" style={{ marginBottom: '1rem' }}>
                    <label>Device OS:</label>
                    <input type="text" value={metadataPreviewData.device_os || ''} onChange={(e) => handleMetadataChange(e, 'device_os')} style={{ width: '100%', padding: '0.5rem', borderRadius: '4px', border: '1px solid #cbd5e1', boxSizing: 'border-box' }} />
                  </div>

                  <div style={{ marginTop: '1.5rem', marginBottom: '1rem' }}>
                    <h4 style={{ borderBottom: '1px solid #e2e8f0', paddingBottom: '0.5rem' }}>Historic Capture Dates (Read-Only)</h4>
                    {Object.keys(metadataPreviewData.historic_capture_dates || {}).length === 0 ? (
                      <p style={{ fontSize: '0.9rem', color: '#64748b', marginTop: '0.5rem' }}>No historic capture dates available.</p>
                    ) : (
                      <div style={{ marginTop: '0.5rem' }}>
                        {Object.entries(metadataPreviewData.historic_capture_dates).map(([filename, date]) => (
                          <div key={filename} className="form-group" style={{ marginBottom: '0.5rem', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '1rem', flexWrap: 'wrap', padding: '0.3rem 0.5rem', background: '#f8fafc', borderRadius: '4px' }}>
                            <span style={{ fontSize: '0.85rem', color: '#334155', wordBreak: 'break-all' }}>{filename}:</span>
                            <span style={{ fontSize: '0.85rem', fontWeight: 600, color: date ? '#0f172a' : '#dc2626' }}>{date || 'EXIF Not Found'}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="modal-actions">
                    <button
                      type="button"
                      onClick={handleSaveAndDownloadZIP}
                      disabled={downloadingZip}
                      style={{ background: '#3b82f6', color: 'white', padding: '0.75rem 1rem', border: 'none', borderRadius: '4px', cursor: downloadingZip ? 'not-allowed' : 'pointer', fontWeight: 'bold' }}
                    >
                      {downloadingZip ? 'Processing...' : '💾 Save & Download ZIP'}
                    </button>
                    <button
                      type="button"
                      onClick={() => setShowMetadataPreviewModal(false)}
                      style={{ background: '#e2e8f0', color: '#1e293b', padding: '0.75rem 1rem', border: 'none', borderRadius: '4px', cursor: 'pointer' }}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Lightbox */}
        {lightboxImage && (
          <div className="lightbox-overlay" onClick={() => setLightboxImage(null)} style={{ position: 'fixed', top: 0, left: 0, width: '100vw', height: '100vh', backgroundColor: 'rgba(0, 0, 0, 0.85)', display: 'flex', justifyContent: 'center', alignItems: 'center', zIndex: 9999, cursor: 'pointer' }}>
            <button className="lightbox-close" onClick={() => setLightboxImage(null)} style={{ position: 'absolute', top: '20px', right: '30px', background: 'none', border: 'none', color: 'white', fontSize: '3rem', cursor: 'pointer' }}>&times;</button>
            <div className="lightbox-content" onClick={e => e.stopPropagation()} style={{ maxWidth: '90vw', maxHeight: '90vh' }}>
              <img src={lightboxImage} alt="Fullscreen" style={{ maxWidth: '100%', maxHeight: '90vh', objectFit: 'contain', borderRadius: '8px' }} />
            </div>
          </div>
        )}

        {/* Floating "Go To Top" Button */}
        {showScrollTop && (
          <button
            type="button"
            onClick={scrollToTop}
            className="admin-scroll-top-btn"
            title="Scroll to top of users table"
            aria-label="Scroll to top"
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <polyline points="18 15 12 9 6 15" />
            </svg>
            <span className="scroll-top-text">Top</span>
          </button>
        )}
      </main>
    </div>
  );
};

export default AdminPanel;

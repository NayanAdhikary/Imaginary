import { useToast } from './Toast';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { apiService } from '../services/api';
import AiBadge from './AiBadge';
import PhotoUpload from './PhotoUpload';
import './Dashboard.css';

const Dashboard = () => {
  const toast = useToast();
  const { userName } = useParams();
  const navigate = useNavigate();
  const [userStatus, setUserStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [replacingPhoto, setReplacingPhoto] = useState({}); // { [photoId]: true/false }
  const [deletingPhoto, setDeletingPhoto] = useState({}); // { [photoId]: true/false }
  const [showEditModal, setShowEditModal] = useState(false);
  const [showProfileModal, setShowProfileModal] = useState(false);
  const [editFormData, setEditFormData] = useState({});
  const [isAdmin, setIsAdmin] = useState(false);
  // eslint-disable-next-line no-unused-vars
  const [isMasterAdmin, setIsMasterAdmin] = useState(false);
  const [adminRole, setAdminRole] = useState('admin');
  const [lightboxImage, setLightboxImage] = useState(null);
  const fileInputRefs = useRef({});
  const fetchSeqRef = useRef(0);

  const fetchUserStatus = useCallback(async () => {
    const seq = ++fetchSeqRef.current;
    try {
      setLoading(true);
      const response = await apiService.getUserStatus(userName);
      if (seq !== fetchSeqRef.current) return;
      if (response && response.user?.id) {
        const uid = String(response.user.id);
        const filterOwned = (arr) => Array.isArray(arr) ? arr.filter(p => !p?.user_id || String(p.user_id) === uid) : [];
        if (response.old_photo_status?.photos) {
          response.old_photo_status.photos = filterOwned(response.old_photo_status.photos);
        }
        if (response.present_photos_status?.photos) {
          response.present_photos_status.photos = filterOwned(response.present_photos_status.photos);
        }
        if (response.post_a_status?.photos) {
          response.post_a_status.photos = filterOwned(response.post_a_status.photos);
        }
        if (response.post_b_status?.photos) {
          response.post_b_status.photos = filterOwned(response.post_b_status.photos);
        }
      }
      setUserStatus(response);
    } catch (err) {
      if (seq !== fetchSeqRef.current) return;
      console.error('Error fetching user status:', err);
      setError(err.response?.data?.error || 'Failed to fetch user status');
    } finally {
      if (seq === fetchSeqRef.current) {
        setLoading(false);
      }
    }
  }, [userName]);

  // Reset status on user transition
  useEffect(() => {
    setUserStatus(null);
    setError('');
  }, [userName]);

  useEffect(() => {
    if (!userName || userName === 'undefined') {
      navigate('/login');
      return;
    }
    
    const isAdminToken = sessionStorage.getItem('adminToken');
    if (isAdminToken) {
      setIsAdmin(true);
      const masterStatus = sessionStorage.getItem('isMasterAdmin');
      if (masterStatus === 'true' || masterStatus === true) {
        setIsMasterAdmin(true);
      }
      setAdminRole(sessionStorage.getItem('adminRole') || 'admin');
    }
    fetchUserStatus();
  }, [userName, fetchUserStatus, navigate]);

  // Listen for Navbar Profile Button click
  useEffect(() => {
    const handleOpenProfile = () => setShowProfileModal(true);
    window.addEventListener('open-user-profile-modal', handleOpenProfile);
    return () => window.removeEventListener('open-user-profile-modal', handleOpenProfile);
  }, []);

  const handleBackToUpload = () => {
    const uploadId = userStatus?.user?.id || userStatus?.user?.name || userName;
    navigate(`/upload/${encodeURIComponent(uploadId)}`);
  };

  const handleReplacePhoto = async (photoId, file) => {
    if (!file) return;
    setReplacingPhoto(prev => ({ ...prev, [photoId]: true }));
    try {
      await apiService.replacePhoto(photoId, file);
      // Refresh dashboard data to show updated photo
      await fetchUserStatus();
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to replace photo.');
    } finally {
      setReplacingPhoto(prev => ({ ...prev, [photoId]: false }));
      // Reset the file input so the same file can be selected again if needed
      if (fileInputRefs.current[photoId]) {
        fileInputRefs.current[photoId].value = '';
      }
    }
  };

  const handleDeletePhoto = async (photoId) => {
    if (!window.confirm("Are you sure you want to delete this photo?")) return;
    setDeletingPhoto(prev => ({ ...prev, [photoId]: true }));
    try {
      await apiService.deletePhoto(photoId);
      // Refresh dashboard data to remove deleted photo
      await fetchUserStatus();
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to delete photo.');
    } finally {
      setDeletingPhoto(prev => ({ ...prev, [photoId]: false }));
    }
  };

  const openEditModal = () => {
    setEditFormData({
      name: userStatus.user.name,
      email: userStatus.user.email,
      mobile_no: userStatus.user.mobile_no,
      dob: userStatus.user.dob,
      android_version: userStatus.user.android_version,
      country: userStatus.user.country || '',
      gender: userStatus.user.gender 
        ? (userStatus.user.gender.toLowerCase() === 'boy' ? 'Male' 
           : userStatus.user.gender.toLowerCase() === 'girl' ? 'Female' 
           : userStatus.user.gender) 
        : '',
      ethnicity: userStatus.user.ethnicity || ''
    });
    setShowEditModal(true);
  };

  const handleEditChange = (e) => {
    const { name, value } = e.target;
    setEditFormData(prev => ({ ...prev, [name]: value }));
  };

  const handleEditSubmit = async (e) => {
    e.preventDefault();
    try {
      setLoading(true);
      await apiService.updateUserProfile(userStatus.user.id, editFormData);
      setShowEditModal(false);

      // If the name changed, we should navigate to the new name URL
      if (editFormData.name !== userName) {
        navigate(`/dashboard/${encodeURIComponent(editFormData.name)}`);
      } else {
        await fetchUserStatus();
      }
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to update profile.');
      setLoading(false);
    }
  };


  const downloadUserZip = async (userId) => {
    try {
      // 1. Fetch metadata
      const metadata = await apiService.getUserExportMetadata(userId);
      
      // 2. Format historic capture dates to be just the date with dashes
      if (metadata && metadata.historic_capture_dates) {
        Object.keys(metadata.historic_capture_dates).forEach(key => {
          let dateStr = metadata.historic_capture_dates[key];
          if (dateStr && typeof dateStr === 'string') {
            metadata.historic_capture_dates[key] = dateStr.split(' ')[0].replace(/:/g, '-');
          }
        });
        
        // 3. Save formatted metadata
        await apiService.updateUserExportMetadata(userId, metadata);
      }

      // 4. Download zip
      const blob = await apiService.exportUserData(userId);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `user_${userId}_data.zip`);
      document.body.appendChild(link);
      link.click();
      link.parentNode.removeChild(link);
    } catch (err) {
      console.error('Failed to download ZIP:', err);
      toast.error('Failed to download ZIP automatically.');
    }
  };

  const handleAdminApprove = async () => {
    if (!window.confirm("Are you sure you want to forcefully approve this user's photos?")) return;
    try {
      setLoading(true);
      await apiService.forceApproveUser(userStatus.user.id);
      await fetchUserStatus();
      toast.success("Success! User forcefully approved. Generating ZIP...");
      await downloadUserZip(userStatus.user.id);
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to force approve photos.');
    } finally {
      setLoading(false);
    }
  };

  const handleNormalApprove = async () => {
    if (!window.confirm("Are you sure you want to run the normal approval process?")) return;
    try {
      setLoading(true);
      await apiService.approvePhotos(userStatus.user.id);
      await fetchUserStatus();
      toast.success("Success! User approved. Generating ZIP...");
      await downloadUserZip(userStatus.user.id);
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to approve photos.');
    } finally {
      setLoading(false);
    }
  };

  const handleAssignPose = async (photoId, pose) => {
    try {
      await apiService.overridePhotoPose(photoId, pose);
      await fetchUserStatus(); // Refresh the data to show the new pose
    } catch (err) {
      toast.error(err.response?.data?.error || 'Failed to assign pose.');
    }
  };

  const handleDownloadImage = async (e, url, filename) => {
    e.preventDefault();
    try {
      const response = await fetch(url);
      const blob = await response.blob();
      const objectUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = filename || 'download.jpg';
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(objectUrl);
    } catch (err) {
      console.error('Download failed', err);
      window.open(url, '_blank');
    }
  };



  const formatDate = (dateString) => {
    if (!dateString) return 'N/A';
    const d = new Date(dateString);
    return (
      <span>
        {d.toLocaleDateString()}<br />{d.toLocaleTimeString()}
      </span>
    );
  };

  const formatExifDate = (exifStr) => {
    if (!exifStr || typeof exifStr !== 'string' || exifStr.trim() === '' || exifStr === 'None' || exifStr === 'null') return 'EXIF Not Found';
    const parts = exifStr.trim().split(' ');
    if (parts.length < 2) return exifStr;
    const datePart = parts[0];
    const timeBits = parts[1].split(':');
    if (timeBits.length < 2) return exifStr;
    let hour = parseInt(timeBits[0], 10);
    const minute = timeBits[1];
    const second = timeBits[2];
    if (isNaN(hour)) return exifStr;
    const ampm = hour >= 12 ? 'PM' : 'AM';
    hour = hour % 12;
    if (hour === 0) hour = 12;
    const padHour = String(hour).padStart(2, '0');
    const timeFormatted = second ? `${padHour}:${minute}:${second} ${ampm}` : `${padHour}:${minute} ${ampm}`;
    return `${datePart} ${timeFormatted}`;
  };

  const formatDOB = (dobStr) => {
    if (!dobStr) return '';
    const parts = dobStr.split('-');
    if (parts.length === 3) {
      return `${parts[2]}-${parts[1]}-${parts[0]}`; // DD-MM-YYYY
    }
    return dobStr;
  };

  if (loading) {
    return (
      <div className="loading-container">
        <div className="loading-spinner"></div>
        <p>Loading dashboard...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="error-container">
        <div className="error-message">{error}</div>
        <button onClick={() => navigate('/')} className="back-btn">
          Go to Registration
        </button>
      </div>
    );
  }

  if (!userStatus) {
    return (
      <div className="error-container">
        <div className="error-message">No data available</div>
        <button onClick={() => navigate('/')} className="back-btn">
          Go to Registration
        </button>
      </div>
    );
  }

  const postAValid = userStatus.post_a_status?.photos?.some(p => p.is_valid || p.validation_results?.is_valid);
  const postBValid = userStatus.post_b_status?.photos?.some(p => p.is_valid || p.validation_results?.is_valid);

  // Variation Rule: Variation A disabled; ALL users are assigned to Pose Variation B
  const isAssignedToPostB = true;

  const isAllComplete = userStatus.old_photo_status.valid &&
    userStatus.present_photos_status.all_valid &&
    (isAssignedToPostB ? postBValid : postAValid);
  const isApproved = userStatus.user.is_approved;

  // Real-time metric counts
  const validOldCount = userStatus.old_photo_status?.photos?.filter(p => p.is_valid || p.validation_results?.is_valid).length || 0;
  const validPresentCount = userStatus.present_photos_status?.photos?.filter(p => p.is_valid || p.validation_results?.is_valid).length || 0;
  const validPostACount = userStatus.post_a_status?.photos?.filter(p => p.is_valid || p.validation_results?.is_valid).length || 0;
  const validPostBCount = userStatus.post_b_status?.photos?.filter(p => p.is_valid || p.validation_results?.is_valid).length || 0;
  const totalPosesCount = validPostACount + validPostBCount;

  return (
    <div className="dashboard-container">
      {/* 1. Dashboard Header Banner */}
      <div className="dashboard-header-banner">
        <div className="dashboard-title-wrap">
          <div className="dashboard-kicker">
            <span>BIOMETRIC IDENTITY VERIFICATION</span>
            <span className="dot-sep">•</span>
            <span>VERIFICATION PROGRESS</span>
          </div>
          <h2 className="dashboard-main-heading">
            {userStatus.user.name}’s Dashboard
            {isApproved ? (
              <span className="approved-badge">✓ APPROVED</span>
            ) : isAllComplete ? (
              <span className="review-badge">⏳ UNDER REVIEW</span>
            ) : (
              <span className="in-progress-badge">📝 IN PROGRESS</span>
            )}
          </h2>
          <p className="dashboard-subheading">
            Monitor automated quality validation, multi-angle head poses, and acceptance status in real time.
          </p>
        </div>

        <div className="dashboard-top-actions">
          <button
            type="button"
            onClick={() => setShowProfileModal(true)}
            className="btn-dash-profile"
            title="View Candidate Profile"
          >
            <span>👤</span>
            <span>My Profile</span>
          </button>

          {adminRole !== 'viewer' && (
            <button onClick={openEditModal} className="btn-dash-edit">
              <span>✏️</span>
              <span>Edit Details</span>
            </button>
          )}

          {!isApproved && adminRole !== 'viewer' && (
            <button onClick={handleBackToUpload} className="btn-dash-upload">
              <span>📸</span>
              <span>Capture Photos</span>
            </button>
          )}
        </div>
      </div>

      {isAdmin && adminRole !== 'viewer' && !isApproved && (
        <div style={{
          background: 'linear-gradient(135deg, #ffffff 0%, #f8fafc 100%)',
          padding: '1.2rem 1.5rem',
          borderRadius: '16px',
          marginBottom: '1.75rem',
          border: '1.5px solid #e2e8f0',
          boxShadow: '0 4px 12px -2px rgba(15, 23, 42, 0.06)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '1rem'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
            <div style={{
              width: '40px',
              height: '40px',
              borderRadius: '10px',
              background: '#fef3c7',
              color: '#d97706',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: '1.25rem',
              flexShrink: 0
            }}>
              ⚡
            </div>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.15rem' }}>
                <span style={{ fontSize: '0.98rem', fontWeight: 800, color: '#0f172a' }}>Admin Override Controls</span>
                <span style={{ fontSize: '0.68rem', fontWeight: 800, textTransform: 'uppercase', background: '#e0f2fe', color: '#0369a1', padding: '0.15rem 0.5rem', borderRadius: '999px', letterSpacing: '0.04em' }}>Staff Only</span>
              </div>
              <p style={{ margin: 0, fontSize: '0.84rem', color: '#64748b' }}>Approve this candidate normally or authorize an administrative verification override.</p>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.65rem' }}>
            <button
              type="button"
              onClick={handleNormalApprove}
              style={{
                background: '#10b981',
                color: '#ffffff',
                border: 'none',
                padding: '0.55rem 1.15rem',
                borderRadius: '10px',
                fontWeight: 700,
                fontSize: '0.88rem',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '0.4rem',
                boxShadow: '0 2px 6px rgba(16, 185, 129, 0.25)',
                transition: 'all 0.15s ease'
              }}
            >
              <span>✓</span>
              <span>Normal Approve</span>
            </button>
            <button
              type="button"
              onClick={handleAdminApprove}
              style={{
                background: '#f59e0b',
                color: '#ffffff',
                border: 'none',
                padding: '0.55rem 1.15rem',
                borderRadius: '10px',
                fontWeight: 700,
                fontSize: '0.88rem',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '0.4rem',
                boxShadow: '0 2px 6px rgba(245, 158, 11, 0.25)',
                transition: 'all 0.15s ease'
              }}
            >
              <span>⚡</span>
              <span>Force Approve</span>
            </button>
          </div>
        </div>
      )}


      <div className="overall-status">
        <h3>🎯 Overall Verification Status</h3>

        {isApproved ? (
          <div className="status-complete">
            <div className="success-icon">🎖️</div>
            <p className="success">Photos Approved & Submitted!</p>
            <p className="success-message">Your photo verification process is complete. No further action is required.</p>
          </div>
        ) : isAllComplete ? (
          <div className="status-complete">
            <div className="success-icon">🎉</div>
            <p className="success">All requirements completed successfully!</p>
            <p className="success-message">Your photos are valid and ready for final submission.</p>
            {isAdmin ? (
              <button onClick={handleAdminApprove} className="upload-btn" style={{ fontSize: '1.1rem', padding: '0.8rem 2rem', backgroundColor: '#f59e0b' }}>
                👑 Admin: Approve User
              </button>
            ) : (
              <p className="success-message" style={{ fontWeight: 'bold' }}>Pending Admin Approval.</p>
            )}
          </div>
        ) : (
          <div className="status-incomplete">
            <div className="warning-icon">⚠️</div>
            <p className="error">Some requirements are not yet met:</p>
            <ul className="requirements-list">
              {!userStatus.old_photo_status.valid && (
                <li>❌ At least 16 valid old photos (with at least 1 older than 1 year) are required</li>
              )}
              {!userStatus.present_photos_status.all_uploaded && (
                <li>❌ All 6 present photos required</li>
              )}
              {userStatus.present_photos_status.all_uploaded && !userStatus.present_photos_status.all_valid && (
                <li>❌ At least 3 photos must be without glasses (Currently: {userStatus.present_photos_status.without_glasses_count} / 3)</li>
              )}
              {!isAssignedToPostB && !postAValid && (
                <li>❌ Valid Post Variation A photo required</li>
              )}
              {isAssignedToPostB && !postBValid && (
                <li>❌ Valid Post Variation B photo required</li>
              )}
            </ul>
          {adminRole !== 'viewer' && (
            <button onClick={handleBackToUpload} className="continue-btn">
              Continue Upload Process
            </button>
          )}
          </div>
        )}
      </div>

      {/* Embedded Live Photo Capture & Upload Station */}
      <div className="dashboard-embedded-capture-section" style={{ marginTop: '3rem', borderTop: '2px solid #e2e8f0', paddingTop: '2.5rem' }}>
        <div style={{ textAlign: 'center', marginBottom: '1.5rem' }}>
          <h2 style={{ fontSize: '1.75rem', fontWeight: 800, color: '#1e293b', margin: '0 0 0.5rem 0' }}>
            📸 Verification Capture & Upload Center
          </h2>
          <p style={{ color: '#64748b', fontSize: '0.95rem', margin: 0 }}>
            Upload gallery photos or capture live selfies & head poses directly below.
          </p>
        </div>
        <PhotoUpload embeddedUserName={userName} />
      </div>
      {/* Dedicated Candidate Profile Drawer / Modal */}
      {showProfileModal && (
        <div className="profile-modal-backdrop" onClick={() => setShowProfileModal(false)}>
          <div className="profile-drawer-dialog" onClick={(e) => e.stopPropagation()}>
            <div className="profile-drawer-header">
              <div className="profile-drawer-title-row">
                <span className="drawer-badge">CANDIDATE PROFILE</span>
                <button
                  type="button"
                  className="drawer-close-btn"
                  onClick={() => setShowProfileModal(false)}
                  aria-label="Close"
                >✕</button>
              </div>

              <div className="profile-hero-banner">
                <div className="profile-avatar-large">
                  {userStatus.user.name.charAt(0).toUpperCase()}
                </div>
                <div className="profile-hero-info">
                  <h3>{userStatus.user.name}</h3>
                  <p>{adminRole === 'viewer' ? '—' : userStatus.user.email}</p>
                  <span className={`profile-status-pill ${isApproved ? 'pill-approved' : 'pill-active'}`}>
                    {isApproved ? '✓ Verified Candidate' : '● Verification In Progress'}
                  </span>
                </div>
              </div>
            </div>

            <div className="profile-drawer-body">
              <h4 className="drawer-section-title">Registration & Device Information</h4>
              <div className="profile-details-grid">
                <div className="profile-field-box">
                  <label>Full Name</label>
                  <span>{userStatus.user.name}</span>
                </div>

                <div className="profile-field-box">
                  <label>Email Address</label>
                  <span>{adminRole === 'viewer' ? '—' : userStatus.user.email}</span>
                </div>

                <div className="profile-field-box">
                  <label>Mobile Number</label>
                  <span>{adminRole === 'viewer' ? '—' : userStatus.user.mobile_no}</span>
                </div>

                <div className="profile-field-box">
                  <label>Date of Birth</label>
                  <span>{formatDOB(userStatus.user.dob)}</span>
                </div>

                <div className="profile-field-box">
                  <label>Operating System</label>
                  <span className="os-badge-chip">
                    {userStatus.user.device_os || (userStatus.user.android_version?.startsWith('iOS') ? 'iOS' : 'Android')}
                  </span>
                </div>

                <div className="profile-field-box">
                  <label>OS Version</label>
                  <span>{userStatus.user.android_version || 'N/A'}</span>
                </div>

                <div className="profile-field-box">
                  <label>Country</label>
                  <span>{userStatus.user.country || 'IN'}</span>
                </div>

                <div className="profile-field-box">
                  <label>Gender</label>
                  <span>
                    {userStatus.user.gender
                      ? (userStatus.user.gender.toLowerCase() === 'boy' ? 'Male'
                         : userStatus.user.gender.toLowerCase() === 'girl' ? 'Female'
                         : userStatus.user.gender)
                      : 'Male'}
                  </span>
                </div>

                <div className="profile-field-box">
                  <label>Ethnicity</label>
                  <span>{userStatus.user.ethnicity || 'South Asian'}</span>
                </div>

                <div className="profile-field-box">
                  <label>Registered Date</label>
                  <span>{formatDate(userStatus.user.created_at)}</span>
                </div>
              </div>
            </div>

            <div className="profile-drawer-footer">
              {adminRole !== 'viewer' && (
                <>
                  <button
                    type="button"
                    className="btn-profile-edit"
                    onClick={() => {
                      setShowProfileModal(false);
                      openEditModal();
                    }}
                  >
                    ✏️ Edit Profile Info
                  </button>
                  <button
                    type="button"
                    className="btn-profile-delete"
                    style={{
                      background: '#fee2e2',
                      color: '#b91c1c',
                      border: '1px solid #fecaca',
                      padding: '0.65rem 1.1rem',
                      borderRadius: '8px',
                      fontWeight: 700,
                      cursor: 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '0.35rem',
                      transition: 'all 0.15s ease'
                    }}
                    onClick={async () => {
                      if (window.confirm(`Are you sure you want to delete ${userStatus.user.name}'s profile and all their photos? This action cannot be undone.`)) {
                        try {
                          await apiService.deleteUser(userStatus.user.id);
                          toast.success('User profile deleted successfully.');
                          navigate('/admin');
                        } catch (err) {
                          toast.error(err.response?.data?.error || 'Failed to delete user profile.');
                        }
                      }
                    }}
                  >
                    🗑️ Delete Profile
                  </button>
                </>
              )}
              <button
                type="button"
                className="btn-profile-close"
                onClick={() => setShowProfileModal(false)}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {showEditModal && (
        <div className="modal-overlay">
          <div className="modal-content" style={{ maxWidth: '500px' }}>
            <h3>Edit Profile</h3>
            <form onSubmit={handleEditSubmit} className="registration-form" style={{ marginTop: '20px' }}>
              <div className="form-group">
                <label>Name:</label>
                <input type="text" name="name" value={editFormData.name || ''} onChange={handleEditChange} required />
              </div>
              <div className="form-group">
                <label>Email:</label>
                <input type="email" name="email" value={editFormData.email || ''} onChange={handleEditChange} required />
              </div>
              <div className="form-group">
                <label>Mobile Number:</label>
                <input type="tel" name="mobile_no" value={editFormData.mobile_no || ''} onChange={handleEditChange} required />
              </div>
              <div className="form-group">
                <label>Date of Birth:</label>
                <input type="date" name="dob" value={editFormData.dob || ''} onChange={handleEditChange} required />
              </div>
              <div className="form-group">
                <label>Android Version:</label>
                <input type="text" name="android_version" value={editFormData.android_version || ''} onChange={handleEditChange} required />
              </div>
              <div className="form-group">
                <label>Country:</label>
                <input type="text" name="country" value={editFormData.country || ''} onChange={handleEditChange} required />
              </div>
              <div className="form-group">
                <label>Gender:</label>
                <select name="gender" value={editFormData.gender || ''} onChange={handleEditChange} required>
                  <option value="">Select</option>
                  <option value="Male">Male</option>
                  <option value="Female">Female</option>
                  <option value="OTHER">OTHER</option>
                </select>
              </div>
              <div className="form-group">
                <label>Ethnicity:</label>
                <input type="text" name="ethnicity" value={editFormData.ethnicity || ''} onChange={handleEditChange} required />
              </div>
              <div className="modal-actions">
                <button type="submit" className="upload-btn">Save Changes</button>
                <button type="button" onClick={() => setShowEditModal(false)} className="delete-btn">Cancel</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {lightboxImage && (
        <div className="lightbox-overlay" onClick={() => setLightboxImage(null)} style={{ position: 'fixed', top: 0, left: 0, width: '100vw', height: '100vh', backgroundColor: 'rgba(0, 0, 0, 0.85)', display: 'flex', justifyContent: 'center', alignItems: 'center', zIndex: 9999, cursor: 'pointer' }}>
          <button className="lightbox-close" onClick={() => setLightboxImage(null)} style={{ position: 'absolute', top: '20px', right: '30px', background: 'none', border: 'none', color: 'white', fontSize: '3rem', cursor: 'pointer' }}>&times;</button>
          <div className="lightbox-content" onClick={e => e.stopPropagation()} style={{ maxWidth: '90vw', maxHeight: '90vh' }}>
            <img src={lightboxImage} alt="Fullscreen" style={{ maxWidth: '100%', maxHeight: '90vh', objectFit: 'contain', borderRadius: '8px' }} />
          </div>
        </div>
      )}
    </div>
  );
};

export default Dashboard;

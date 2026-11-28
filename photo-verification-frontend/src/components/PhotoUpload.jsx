import React, { useState, useRef, useCallback, useEffect, useMemo } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { apiService } from '../services/api';
import LiveCaptureModal from './LiveCaptureModal';
import ProcessingModal from './ProcessingModal';
import PhotoTaskCard from './PhotoTaskCard';
import { SELFIE_TASKS, POSE_A_TASKS, POSE_B_TASKS } from '../config/photoTasks';
import { useToast } from './Toast';
import './PhotoUpload.css';

// Mobile-Friendly Swipeable Example Carousel with Dot Indicators
// eslint-disable-next-line no-unused-vars
const ExampleCarousel = ({ photos, categoryLabel, onSelectImage }) => {
  const [activeIndex, setActiveIndex] = useState(0);
  const scrollRef = useRef(null);

  if (!photos || photos.length === 0) {
    return (
      <div className="example-empty-box">
        <span>No example images available for {categoryLabel}.</span>
      </div>
    );
  }

  const handleScroll = () => {
    if (scrollRef.current) {
      const { scrollLeft, clientWidth } = scrollRef.current;
      const idx = Math.round(scrollLeft / Math.max(1, clientWidth * 0.75));
      setActiveIndex(Math.min(photos.length - 1, Math.max(0, idx)));
    }
  };

  const scrollToSlide = (idx) => {
    if (scrollRef.current) {
      const cardWidth = scrollRef.current.clientWidth * 0.75;
      scrollRef.current.scrollTo({ left: idx * cardWidth, behavior: 'smooth' });
      setActiveIndex(idx);
    }
  };

  return (
    <div className="example-carousel-wrapper">
      <div className="example-carousel-track" ref={scrollRef} onScroll={handleScroll}>
        {photos.map((photo, i) => {
          const imgUrl = `${process.env.REACT_APP_API_URL || 'https://api.frinksyn.com/api'}/example-photos/${photo.id}/file`;
          return (
            <div key={photo.id || i} className="example-carousel-card" onClick={() => onSelectImage(imgUrl)}>
              <img
                src={imgUrl}
                alt={`Example for ${photo.category || categoryLabel}`}
                className="example-carousel-img"
              />
              <div className="example-carousel-tag">
                {(photo.category || categoryLabel).replace('present_', '')}
              </div>
            </div>
          );
        })}
      </div>
      {photos.length > 1 && (
        <div className="example-carousel-dots">
          {photos.map((_, i) => (
            <button
              key={i}
              type="button"
              className={`carousel-dot ${i === activeIndex ? 'active' : ''}`}
              onClick={() => scrollToSlide(i)}
              aria-label={`View example ${i + 1}`}
            />
          ))}
        </div>
      )}
    </div>
  );
};

const PhotoUpload = ({ embeddedUserName = null }) => {
  const { userName: routeUserName } = useParams();
  const userName = embeddedUserName || routeUserName;
  const navigate = useNavigate();
  const toast = useToast();

  const isNumericParam = userName && /^\d+$/.test(String(userName).trim());
  const initialUserId = isNumericParam ? parseInt(String(userName).trim(), 10) : null;
  const [actualUserId, setActualUserId] = useState(initialUserId);
  // eslint-disable-next-line no-unused-vars
  const [userGender, setUserGender] = useState('');
  // Sequence: Step 1 (Historical) -> Step 2 (Selfies) -> Step 3 (Poses) -> Step 4 (Review/Hand In)
  const [currentStep, setCurrentStep] = useState('old'); 
  const [presentPhotos, setPresentPhotos] = useState([]);
  const [postAPhotos, setPostAPhotos] = useState([]);
  const [postBPhotos, setPostBPhotos] = useState([]);
  const [oldPhotos, setOldPhotos] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [showCamera, setShowCamera] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [examplePhotos, setExamplePhotos] = useState([]);
  const [selectedImage, setSelectedImage] = useState(null);
  const [displayName, setDisplayName] = useState(userName);
  const [duplicateDateWarning, setDuplicateDateWarning] = useState('');
  const [showWhyModal, setShowWhyModal] = useState(false);

  // Helper to reliably resolve the active target user ID with zero stale bleed
  const getResolvedUserId = useCallback(() => {
    if (actualUserId) return actualUserId;
    if (userName && /^\d+$/.test(String(userName).trim())) {
      return parseInt(String(userName).trim(), 10);
    }
    return null;
  }, [actualUserId, userName]);

  // Clean slate on candidate transition: reset all photos and state when userName changes
  useEffect(() => {
    const numericId = (userName && /^\d+$/.test(String(userName).trim())) ? parseInt(String(userName).trim(), 10) : null;
    setActualUserId(numericId);
    setDisplayName(userName);
    setOldPhotos([]);
    setPresentPhotos([]);
    setPostAPhotos([]);
    setPostBPhotos([]);
    setError('');
    setDuplicateDateWarning('');
  }, [userName]);

  const getPhotoFormat = (photo, val = {}) => {
    const rawFmt = photo?.file_format || val?.file_format;
    if (rawFmt) return String(rawFmt).toUpperCase();
    const srcName = photo?.custom_filename || photo?.file_path || '';
    const match = String(srcName).match(/\.([a-zA-Z0-9]+)$/);
    if (match) {
      const ext = match[1].toUpperCase();
      return ext === 'JPEG' ? 'JPG' : ext;
    }
    return 'JPG';
  };

  const getFriendlyError = (err, fallback = 'Upload failed. Please try again.') => {
    const raw = err?.response?.data?.error;
    if (!raw || typeof raw !== 'string') return fallback;
    const lower = raw.toLowerCase();
    if (lower.includes('database is locked') || lower.includes('sqlite') || lower.includes('sqlalchemy') || lower.includes('[sql:') || lower.includes('traceback') || lower.includes('operationalerror')) {
      return 'The server is temporarily busy saving photos. Please wait a moment and try again.';
    }
    return raw;
  };
  const [uploadModal, setUploadModal] = useState({
    isOpen: false,
    title: "Processing Photo",
    stage: "historical",
    current: 1,
    total: 1,
    fileName: "",
    percent: 0,
    phase: 1
  });

  // Guided Step-by-Step Task States & Cooldown
  const [activeSelfieIndex, setActiveSelfieIndex] = useState(0);
  const [activePoseAIndex, setActivePoseAIndex] = useState(0);
  const [activePoseBIndex, setActivePoseBIndex] = useState(0);
  const [selfieCooldownSeconds, setSelfieCooldownSeconds] = useState(0);
  const [activeTaskForCamera, setActiveTaskForCamera] = useState(null);
  const [replacingPhotoId, setReplacingPhotoId] = useState(null);
  const [retakeTimestamps, setRetakeTimestamps] = useState({});
  const [showAllPresentPhotos, setShowAllPresentPhotos] = useState(true);
  const [showAllPostAPhotos, setShowAllPostAPhotos] = useState(true);
  const [showAllPostBPhotos, setShowAllPostBPhotos] = useState(true);

  // Cooldown countdown timer for candidate selfie pacing
  useEffect(() => {
    if (selfieCooldownSeconds <= 0) return;
    const interval = setInterval(() => {
      setSelfieCooldownSeconds(prev => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => clearInterval(interval);
  }, [selfieCooldownSeconds]);

  const handleDragOver = (e) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e, uploadHandler) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const fakeEvent = { target: { files: e.dataTransfer.files } };
      uploadHandler(fakeEvent);
    }
  };

  const loadSeqRef = useRef(0);

  // Fetch existing user photos on load
  const loadUserPhotos = useCallback(async () => {
    if (!userName || userName === 'undefined') {
      navigate('/login');
      return;
    }

    const seq = ++loadSeqRef.current;
    // Sync session to the currently viewed candidate for normal non-admin sessions
    const isAdminUser = Boolean(sessionStorage.getItem('adminToken'));
    if (!isAdminUser && userName && userName !== 'undefined') {
      sessionStorage.setItem('userName', userName);
    }

    try {
      setLoading(true);
      const data = await apiService.getUserStatus(userName);
      if (seq !== loadSeqRef.current) return;
      if (data) {
        const resolvedUid = data.user?.id;
        if (resolvedUid) {
          setActualUserId(resolvedUid);
          if (!isAdminUser) {
            sessionStorage.setItem('userId', String(resolvedUid));
            sessionStorage.setItem('userName', data.user.name || String(resolvedUid));
          }
        }
        const belongsToTarget = (p) => !p?.user_id || !resolvedUid || String(p.user_id) === String(resolvedUid);
        if (data.user?.name) setDisplayName(data.user.name);
        if (data.user?.gender) setUserGender(data.user.gender);
        const oldList = (data.old_photo_status?.photos || data.old_photos_status?.photos || []).filter(belongsToTarget);
        if (oldList) {
          setOldPhotos(oldList);
          const foundDup = oldList.find(p => {
            const reasons = p.validation_results?.rejection_reasons || [];
            return reasons.some(r => r.toLowerCase().includes('duplicate date'));
          });
          if (foundDup) {
            const r = (foundDup.validation_results?.rejection_reasons || []).find(x => x.toLowerCase().includes('duplicate date'));
            setDuplicateDateWarning(r || 'Duplicate date: Multiple historical photos share the same capture date.');
          }
        }

        const presentList = (data.present_photos_status?.photos || data.present_photo_status?.photos || []).filter(belongsToTarget);
        if (presentList) setPresentPhotos(presentList);

        const postAList = (data.post_a_status?.photos || data.post_a_photo_status?.photos || []).filter(belongsToTarget);
        if (postAList) setPostAPhotos(postAList);

        const postBList = (data.post_b_status?.photos || data.post_b_photo_status?.photos || []).filter(belongsToTarget);
        if (postBList) setPostBPhotos(postBList);
      }
    } catch (err) {
      console.error('Error loading photos:', err);
      setError('Failed to load existing photos.');
    } finally {
      setLoading(false);
    }
  }, [userName, navigate]);

  useEffect(() => {
    loadUserPhotos();
    apiService.getExamplePhotos().then(data => {
      setExamplePhotos(data.photos || []);
    }).catch(err => console.error('Failed to fetch example photos:', err));
  }, [loadUserPhotos]);

  const validateFileSize = (file, isOld = true) => {
    if (isOld && file.size < 128 * 1024) {
      setError(`File "${file.name}" is too small (${(file.size / 1024).toFixed(1)}KB). Minimum size is 128KB.`);
      return false;
    }
    if (!isOld && file.size < 128 * 1024) {
      setError(`File "${file.name}" is too small (${(file.size / 1024).toFixed(1)}KB). Minimum size is 128KB.`);
      return false;
    }
    return true;
  };

  // Upload old historical photos (multiple allowed, no restrictive clauses)
  const handleOldPhotosUpload = async (e) => {
    const files = Array.from(e.target.files);
    if (!files || files.length === 0) return;

    setDuplicateDateWarning(''); // Clear previous warning

    const validFiles = files.filter(f => validateFileSize(f, true));
    if (validFiles.length === 0) {
      e.target.value = '';
      return;
    }

    for (let i = 0; i < validFiles.length; i++) {
      const file = validFiles[i];

      try {
        setLoading(true);
        setUploadModal({
          isOpen: true,
          title: "Verifying Historical Photo",
          stage: "historical",
          current: i + 1,
          total: validFiles.length,
          fileName: file.name,
          percent: 25,
          phase: 1
        });

        // Fast staggered phase update for professional visual feedback
        const p2Timer = setTimeout(() => {
          setUploadModal(prev => prev.isOpen ? { ...prev, phase: 2, percent: 65 } : prev);
        }, 220);

        const p3Timer = setTimeout(() => {
          setUploadModal(prev => prev.isOpen ? { ...prev, phase: 3, percent: 90 } : prev);
        }, 450);

        const targetUserId = getResolvedUserId();
        if (!targetUserId) {
          setError('Candidate session not resolved. Please reload.');
          return;
        }

        const response = await apiService.uploadOldPhoto(targetUserId, [file]);
        clearTimeout(p2Timer);
        clearTimeout(p3Timer);

        setUploadModal(prev => ({ ...prev, percent: 100, phase: 3 }));

        if (response.photos) {
          const previewUrl = URL.createObjectURL(file);
          const photosWithPreview = response.photos.map(p => ({
            ...p,
            preview_url: previewUrl
          }));
          setOldPhotos(prev => [...prev, ...photosWithPreview]);

          const allValidations = response.all_validations || (response.validation_results ? [response.validation_results] : []);
          for (const vr of allValidations) {
            const reasons = vr.rejection_reasons || [];
            const dupReason = reasons.find(r => r.toLowerCase().includes('duplicate date'));
            if (dupReason) {
              setDuplicateDateWarning(dupReason);
              toast.error(dupReason);
              break;
            }
          }
        } else {
          await loadUserPhotos();
        }
      } catch (err) {
        console.error('Upload error:', err);
        setError(getFriendlyError(err, 'Upload failed. Please try again.'));
        toast.error(err.response?.data?.error || 'Upload failed. Please try again.');
      } finally {
        setLoading(false);
        setTimeout(() => {
          setUploadModal(prev => ({ ...prev, isOpen: false }));
        }, 300);
      }
    }
    e.target.value = '';
  };

  // Upload present photos
  const uploadPresentPhotos = useCallback(async (files) => {
    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      try {
        setLoading(true);
        setUploadModal({
          isOpen: true,
          title: "Analyzing Selfie Capture",
          stage: "present",
          current: i + 1,
          total: files.length,
          fileName: file.name,
          percent: 30,
          phase: 1
        });

        const p2Timer = setTimeout(() => {
          setUploadModal(prev => prev.isOpen ? { ...prev, phase: 2, percent: 70 } : prev);
        }, 220);

        const targetUserId = getResolvedUserId();
        if (!targetUserId) {
          setError('Candidate session not resolved. Please reload.');
          return;
        }

        const response = await apiService.uploadPresentPhotos(targetUserId, [file]);
        clearTimeout(p2Timer);
        setUploadModal(prev => ({ ...prev, percent: 100, phase: 3 }));

        if (response?.photos && response.photos.length > 0) {
          setPresentPhotos(prev => {
            const existingIds = new Set(prev.map(p => p.id));
            const newPhotos = response.photos.filter(p => !existingIds.has(p.id));
            return [...prev, ...newPhotos];
          });
        }
        await loadUserPhotos();
      } catch (err) {
        console.error('Upload error:', err);
        setError(getFriendlyError(err, 'Upload failed. Please try again.'));
        toast.error(err.response?.data?.error || 'Upload failed.');
      } finally {
        setLoading(false);
        setTimeout(() => {
          setUploadModal(prev => ({ ...prev, isOpen: false }));
        }, 300);
      }
    }
  }, [getResolvedUserId, loadUserPhotos, toast]);

  // eslint-disable-next-line no-unused-vars
  const handlePresentFilesUpload = async (e) => {
    const files = Array.from(e.target.files);
    if (!files || files.length === 0) return;

    for (const file of files) {
      if (!validateFileSize(file, false)) {
        return;
      }
    }

    await uploadPresentPhotos(files);
    e.target.value = '';
  };

  const uploadPostAPhotos = useCallback(async (files) => {
    if (!files || files.length === 0) return;

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      try {
        setLoading(true);
        setUploadModal({
          isOpen: true,
          title: "Validating Pose A Alignment",
          stage: "post_a",
          current: i + 1,
          total: files.length,
          fileName: file.name,
          percent: 30,
          phase: 1
        });

        const p2Timer = setTimeout(() => {
          setUploadModal(prev => prev.isOpen ? { ...prev, phase: 2, percent: 70 } : prev);
        }, 220);

        const targetUserId = getResolvedUserId();
        if (!targetUserId) {
          setError('Candidate session not resolved. Please reload.');
          return;
        }

        const response = await apiService.uploadPostAPhotos(targetUserId, [file]);
        clearTimeout(p2Timer);
        setUploadModal(prev => ({ ...prev, percent: 100, phase: 3 }));

        if (response?.photos && response.photos.length > 0) {
          setPostAPhotos(prev => {
            const existingIds = new Set(prev.map(p => p.id));
            const newPhotos = response.photos.filter(p => !existingIds.has(p.id));
            return [...prev, ...newPhotos];
          });
        }
        await loadUserPhotos();
      } catch (err) {
        console.error('Upload error:', err);
        setError(getFriendlyError(err, 'Upload failed. Please try again.'));
        toast.error(err.response?.data?.error || 'Upload failed.');
      } finally {
        setLoading(false);
        setTimeout(() => {
          setUploadModal(prev => ({ ...prev, isOpen: false }));
        }, 300);
      }
    }
  }, [getResolvedUserId, loadUserPhotos, toast]);

  // eslint-disable-next-line no-unused-vars
  const handlePostAFilesUpload = async (e) => {
    const files = Array.from(e.target.files);
    if (!files || files.length === 0) return;

    for (const file of files) {
      if (!validateFileSize(file, false)) {
        return;
      }
    }

    await uploadPostAPhotos(files);
    e.target.value = '';
  };

  const uploadPostBPhotos = useCallback(async (files) => {
    if (!files || files.length === 0) return;

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      try {
        setLoading(true);
        setUploadModal({
          isOpen: true,
          title: "Validating Pose B Alignment",
          stage: "post_b",
          current: i + 1,
          total: files.length,
          fileName: file.name,
          percent: 30,
          phase: 1
        });

        const p2Timer = setTimeout(() => {
          setUploadModal(prev => prev.isOpen ? { ...prev, phase: 2, percent: 70 } : prev);
        }, 220);

        const targetUserId = getResolvedUserId();
        if (!targetUserId) {
          setError('Candidate session not resolved. Please reload.');
          return;
        }

        const response = await apiService.uploadPostBPhotos(targetUserId, [file]);
        clearTimeout(p2Timer);
        setUploadModal(prev => ({ ...prev, percent: 100, phase: 3 }));

        if (response?.photos && response.photos.length > 0) {
          setPostBPhotos(prev => {
            const existingIds = new Set(prev.map(p => p.id));
            const newPhotos = response.photos.filter(p => !existingIds.has(p.id));
            return [...prev, ...newPhotos];
          });
        }
        await loadUserPhotos();
      } catch (err) {
        console.error('Upload error:', err);
        setError(getFriendlyError(err, 'Upload failed. Please try again.'));
        toast.error(err.response?.data?.error || 'Upload failed.');
      } finally {
        setLoading(false);
        setTimeout(() => {
          setUploadModal(prev => ({ ...prev, isOpen: false }));
        }, 300);
      }
    }
  }, [getResolvedUserId, loadUserPhotos, toast]);

  // eslint-disable-next-line no-unused-vars
  const handlePostBFilesUpload = async (e) => {
    const files = Array.from(e.target.files);
    if (!files || files.length === 0) return;

    for (const file of files) {
      if (!validateFileSize(file, false)) {
        return;
      }
    }

    await uploadPostBPhotos(files);
    e.target.value = '';
  };

  // Delete a specific photo
  const handleDeletePhoto = async (photoId, type) => {
    if (!window.confirm('Are you sure you want to remove this image?')) return;
    try {
      setLoading(true);
      await apiService.deletePhoto(photoId);
      if (type === 'old') {
        setOldPhotos(prev => prev.filter(p => p.id !== photoId));
      } else if (type === 'present') {
        setPresentPhotos(prev => prev.filter(p => p.id !== photoId));
      } else if (type === 'post_a') {
        setPostAPhotos(prev => prev.filter(p => p.id !== photoId));
      } else if (type === 'post_b') {
        setPostBPhotos(prev => prev.filter(p => p.id !== photoId));
      }
    } catch (err) {
      console.error('Delete error:', err);
      setError('Failed to delete photo. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  // Remove all photos for a category
  const handleRemoveAllPhotos = async (type) => {
    const labels = { old: 'Historical', present: 'Present Neutral', post_a: 'Variation A', post_b: 'Variation B' };
    const label = labels[type] || type;
    if (!window.confirm(`Are you sure you want to delete ALL ${label} photos? This cannot be undone.`)) return;

    try {
      setLoading(true);
      const toDelete = type === 'old' ? [...oldPhotos]
        : type === 'present' ? [...presentPhotos]
        : type === 'post_a' ? [...postAPhotos]
        : [...postBPhotos];

      await Promise.all(toDelete.map(p => apiService.deletePhoto(p.id).catch(e => console.warn(`Failed to delete photo ${p.id}:`, e))));

      if (type === 'old') setOldPhotos([]);
      else if (type === 'present') setPresentPhotos([]);
      else if (type === 'post_a') setPostAPhotos([]);
      else if (type === 'post_b') setPostBPhotos([]);

    } catch (err) {
      console.error('Error deleting all photos:', err);
      setError('Failed to remove all photos. Some may have been left behind.');
    } finally {
      setLoading(false);
    }
  };

  // Helper to match photos to pose tasks accurately
  const getPosePhoto = useCallback((photos, poseKey, poseIndex) => {
    if (!photos || photos.length === 0) return null;
    const found = photos.find(p => {
      const val = p.validation_results || {};
      const detected = (val.detected_pose || '').toLowerCase();
      if (poseKey === 'up' && detected === 'up') return true;
      if (poseKey === 'down' && detected === 'down') return true;
      if (poseKey === 'left' && detected === 'left') return true;
      if (poseKey === 'right' && detected === 'right') return true;
      if (poseKey === 'up_left' && (detected === 'up-left' || detected === 'up_left')) return true;
      if (poseKey === 'up_right' && (detected === 'up-right' || detected === 'up_right')) return true;
      if (poseKey === 'down_left' && (detected === 'down-left' || detected === 'down_left')) return true;
      if (poseKey === 'down_right' && (detected === 'down-right' || detected === 'down_right')) return true;
      return false;
    });
    return found || photos[poseIndex] || null;
  }, []);

  const getTaskExampleUrl = useCallback((categoryOrTag, stage) => {
    if (stage === 'Pose_Variation_A' || categoryOrTag?.toLowerCase().includes('pose_a') || categoryOrTag?.toLowerCase().includes('pose_1') || categoryOrTag?.toLowerCase().includes('pose_2') || categoryOrTag?.toLowerCase().includes('pose_3') || categoryOrTag?.toLowerCase().includes('pose_4')) {
      return "/variation_a_guide.jpg";
    }
    if (stage === 'Pose_Variation_B' || categoryOrTag?.toLowerCase().includes('pose_b') || categoryOrTag?.toLowerCase().includes('pose_5') || categoryOrTag?.toLowerCase().includes('pose_6') || categoryOrTag?.toLowerCase().includes('pose_7') || categoryOrTag?.toLowerCase().includes('pose_8')) {
      return "/variation_b_guide.jpg";
    }
    if (!categoryOrTag || !examplePhotos || examplePhotos.length === 0) return null;
    const key = categoryOrTag.toLowerCase();
    const match = examplePhotos.find(p => {
      const cat = (p.category || '').toLowerCase();
      return cat.includes(key) || key.includes(cat);
    });
    if (match) {
      return `${process.env.REACT_APP_API_URL || 'https://api.frinksyn.com/api'}/example-photos/${match.id}/file`;
    }
    return null;
  }, [examplePhotos]);

  const handleTaskCapture = useCallback((task, photoId = null) => {
    const isAdminUser = Boolean(sessionStorage.getItem('adminToken'));
    if (!photoId && !isAdminUser && selfieCooldownSeconds > 0) {
      toast.info(`Please wait ${selfieCooldownSeconds}s before capturing the next photo.`);
      return;
    }
    setReplacingPhotoId(photoId);
    setActiveTaskForCamera(task);
    setShowCamera(true);
  }, [selfieCooldownSeconds, toast]);

  const handleTaskUpload = useCallback(async (file, task) => {
    if (!file) return;
    const isAdminUser = Boolean(sessionStorage.getItem('adminToken'));
    if (task.stage === 'Present_Neutral') {
      await uploadPresentPhotos([file]);
      if (!isAdminUser) {
        setSelfieCooldownSeconds(60);
      }
      setActiveSelfieIndex(prev => Math.min(5, prev + 1));
    } else if (task.stage === 'Pose_Variation_A') {
      await uploadPostAPhotos([file]);
      if (!isAdminUser) {
        setSelfieCooldownSeconds(60);
      }
      setActivePoseAIndex(prev => Math.min(3, prev + 1));
    } else if (task.stage === 'Pose_Variation_B') {
      await uploadPostBPhotos([file]);
      if (!isAdminUser) {
        setSelfieCooldownSeconds(60);
      }
      setActivePoseBIndex(prev => Math.min(3, prev + 1));
    }
  }, [uploadPresentPhotos, uploadPostAPhotos, uploadPostBPhotos]);

  const handleTaskRetake = useCallback(async (photo, task) => {
    if (photo && photo.id) {
      const type = task.stage === 'Present_Neutral' ? 'present' : (task.stage === 'Pose_Variation_A' ? 'post_a' : 'post_b');
      await handleDeletePhoto(photo.id, type);
    }
  }, []);

  const handleDownloadSingleImage = async (e, photoRef, defaultName = 'photo_hd.jpg') => {
    if (e) {
      e.preventDefault();
      e.stopPropagation();
    }
    try {
      const apiBase = process.env.REACT_APP_API_URL || 'https://api.frinksyn.com/api';
      let downloadUrl = '';

      if (typeof photoRef === 'number' || (typeof photoRef === 'string' && /^\d+$/.test(photoRef))) {
        downloadUrl = `${apiBase}/photos/${photoRef}/download-with-exif?high_res=1`;
      } else if (typeof photoRef === 'object' && photoRef?.id) {
        downloadUrl = `${apiBase}/photos/${photoRef.id}/download-with-exif?high_res=1`;
      } else {
        const directUrl = apiService.getPhotoUrl(photoRef);
        if (directUrl.includes('/photos/') && !directUrl.includes('download-with-exif')) {
          downloadUrl = directUrl.replace(/\/file(\?.*)?$/, '/download-with-exif?high_res=1');
        } else {
          downloadUrl = directUrl;
        }
      }

      const res = await fetch(downloadUrl);
      const blob = await res.blob();
      const objUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objUrl;
      link.download = defaultName;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(objUrl);
    } catch (err) {
      console.error('Download failed', err);
      const resolvedUrl = apiService.getPhotoUrl(photoRef);
      window.open(resolvedUrl, '_blank');
    }
  };

  const validOldPhotos = oldPhotos.filter(p => p.is_valid || p.validation_results?.is_valid);
  const validPresentPhotos = presentPhotos.filter(p => p.is_valid || p.validation_results?.is_valid);

  // Validate whether a string is a genuine, readable EXIF date (YYYY:MM:DD or YYYY-MM-DD)
  const isValidExifDate = (dateStr) => {
    if (!dateStr || typeof dateStr !== 'string') return false;
    const clean = dateStr.trim();
    if (!clean || clean === 'None' || clean === 'null' || clean === 'undefined' || clean.startsWith('0000')) {
      return false;
    }
    const datePart = clean.split(' ')[0].replace(/[-/]/g, ':');
    const bits = datePart.split(':');
    if (bits.length < 3) return false;
    const year = parseInt(bits[0], 10);
    const month = parseInt(bits[1], 10);
    const day = parseInt(bits[2], 10);
    if (isNaN(year) || isNaN(month) || isNaN(day)) return false;
    if (year < 1900 || year > 2100 || month < 1 || month > 12 || day < 1 || day > 31) return false;
    return true;
  };

  // Helper to parse genuine EXIF timestamp into separated date and 12-hour time components.
  // NEVER uses fallback dates or current system dates.
  const parseExifParts = (dateStr) => {
    if (!isValidExifDate(dateStr)) return { date: '', time: '' };
    const rawStr = dateStr.trim();
    const parts = rawStr.split(' ');
    const datePart = parts[0].replace(/[-/]/g, ':');
    if (parts.length < 2) return { date: datePart, time: '' };
    const timePart = parts[1];
    const ampmDirect = parts[2] || '';
    const timeBits = timePart.split(':');
    if (timeBits.length < 2) return { date: datePart, time: timePart + (ampmDirect ? ` ${ampmDirect}` : '') };
    let hour = parseInt(timeBits[0], 10);
    const minute = timeBits[1];
    const second = timeBits[2] ? timeBits[2].split('.')[0] : '';
    if (isNaN(hour)) return { date: datePart, time: timePart };
    let ampm = ampmDirect || (hour >= 12 ? 'PM' : 'AM');
    if (!ampmDirect) {
      hour = hour % 12;
      if (hour === 0) hour = 12;
    }
    const padHour = String(hour).padStart(2, '0');
    const timeFormatted = second ? `${padHour}:${minute}:${second} ${ampm}` : `${padHour}:${minute} ${ampm}`;
    return { date: datePart, time: timeFormatted };
  };

  const formatExifDateOnly = (dateStr) => {
    if (!isValidExifDate(dateStr)) return 'EXIF Not Found';
    const { date } = parseExifParts(dateStr);
    return date || 'EXIF Not Found';
  };

  const formatExifTimeOnly = (dateStr) => {
    if (!isValidExifDate(dateStr)) return '-';
    const { time } = parseExifParts(dateStr);
    return time || '-';
  };

  const formatExif12Hr = (dateStr) => {
    if (!isValidExifDate(dateStr)) return 'EXIF Not Found';
    const { date, time } = parseExifParts(dateStr);
    return time ? `${date} ${time}` : date;
  };

  // Helper to find admin-uploaded example photo for a selfie index (0 to 5)
  const getSelfieExampleUrl = useCallback((selfieIdx) => {
    if (!examplePhotos || examplePhotos.length === 0) return null;
    const targetFilename = `selfie_${selfieIdx + 1}`;
    const genderKey = (userGender || 'Male').toLowerCase();

    // 1. Prioritize matching gender + filename
    let matched = examplePhotos.find(p => {
      const cat = (p.category || '').toLowerCase();
      const path = (p.file_path || '').toLowerCase();
      return cat.includes('present') && cat.includes(genderKey) && path.includes(targetFilename);
    });

    // 2. Fallback to any gender with matching filename
    if (!matched) {
      matched = examplePhotos.find(p => {
        const cat = (p.category || '').toLowerCase();
        const path = (p.file_path || '').toLowerCase();
        return cat.includes('present') && path.includes(targetFilename);
      });
    }

    // 3. Fallback to matching gender by position index
    if (!matched) {
      const genderPresentPhotos = examplePhotos.filter(p => {
        const cat = (p.category || '').toLowerCase();
        return cat.includes('present') && cat.includes(genderKey);
      });
      if (genderPresentPhotos[selfieIdx]) {
        matched = genderPresentPhotos[selfieIdx];
      }
    }

    // 4. Fallback to any present photo by position index
    if (!matched) {
      const anyPresentPhotos = examplePhotos.filter(p => (p.category || '').toLowerCase().includes('present'));
      if (anyPresentPhotos[selfieIdx]) {
        matched = anyPresentPhotos[selfieIdx];
      }
    }

    if (matched && matched.id) {
      return `${process.env.REACT_APP_API_URL || 'https://api.frinksyn.com/api'}/example-photos/${matched.id}/file`;
    }
    return null;
  }, [examplePhotos, userGender]);

  // Helper to find admin-uploaded example photo for a specific pose direction
  const getPoseExampleUrl = useCallback((isVariationA, poseKey) => {
    if (!examplePhotos || examplePhotos.length === 0) return null;
    const genderKey = (userGender || 'Male').toLowerCase();
    const prefix = isVariationA ? 'posta_' : 'postb_';
    const targetCategoryWithGender = `${prefix}${poseKey}_${userGender || 'Male'}`.toLowerCase();
    const targetCategoryPrefix = `${prefix}${poseKey}`.toLowerCase();

    // 1. Exact match with gender (e.g. posta_up_Male, postb_up_left_Male)
    let matched = examplePhotos.find(p => (p.category || '').toLowerCase() === targetCategoryWithGender);

    // 2. Match category prefix (e.g. posta_up)
    if (!matched) {
      matched = examplePhotos.find(p => (p.category || '').toLowerCase().startsWith(targetCategoryPrefix));
    }

    // 3. Match in file_path or category containing key
    if (!matched) {
      matched = examplePhotos.find(p => {
        const cat = (p.category || '').toLowerCase();
        const path = (p.file_path || '').toLowerCase();
        const expectedVar = isVariationA ? 'posta' : 'postb';
        return (cat.includes(expectedVar) || path.includes(expectedVar)) && (cat.includes(poseKey) || path.includes(poseKey));
      });
    }

    if (matched && matched.id) {
      return `${process.env.REACT_APP_API_URL || 'https://api.frinksyn.com/api'}/example-photos/${matched.id}/file`;
    }
    return null;
  }, [examplePhotos, userGender]);

  
  // Admin check
  const isAdminUser = Boolean(sessionStorage.getItem('adminToken'));

  // Variation Rule: Variation A disabled; ALL users are assigned to Pose Variation B
  const isAssignedVariationB = true;
  const isAssignedVariationA = false;

  // Progress calculations: 6 selfies + 4 assigned poses = 10 items total
  const completedSelfies = Math.min(6, validPresentPhotos.length);
  const completedPoseA = Math.min(4, postAPhotos.length);
  const completedPoseB = Math.min(4, postBPhotos.length);
  const completedAssignedPoses = isAssignedVariationA ? completedPoseA : completedPoseB;
  const globalCompletedCount = completedSelfies + completedAssignedPoses;
  const globalProgressPercent = Math.min(100, Math.round((globalCompletedCount / 10) * 100));

  // Duplicate date check: STRICTLY for historical photos only with genuine EXIF (excluding photos with missing EXIF)
  const historicalDateCounts = useMemo(() => {
    const counts = {};
    oldPhotos.forEach(p => {
      const val = p.validation_results || {};
      const hasMissingDate = val.rejection_reasons?.some(r =>
        typeof r === 'string' && (
          r.toLowerCase().includes('missing actual date') ||
          r.toLowerCase().includes('missing exif') ||
          r.toLowerCase().includes('no digital exif')
        )
      ) || val.metadata_status === 'missing' || val.metadata_status === 'metadata_missing';
      if (hasMissingDate) return;

      const raw = val.exif_date || p.exif_date;
      if (raw && isValidExifDate(raw)) {
        const norm = String(raw).trim().split(' ')[0].replace(/[-/]/g, ':');
        counts[norm] = (counts[norm] || 0) + 1;
      }
    });
    return counts;
  }, [oldPhotos]);

  const hasDuplicateHistoricalDates = useMemo(() => {
    return Object.values(historicalDateCounts).some(c => c > 1);
  }, [historicalDateCounts]);

  const isSelfiesSatisfied = validPresentPhotos.length >= 6;
  const isPosesSatisfied = isAssignedVariationA ? (postAPhotos.length >= 2) : (postBPhotos.length >= 2);
  const isHistorySatisfied = oldPhotos.length >= 3 && !hasDuplicateHistoricalDates;
  const isReadyForHandIn = isSelfiesSatisfied && isPosesSatisfied && isHistorySatisfied;

  // Sequence progression: Historical (Step 1) -> Selfies (Step 2) -> Poses (Step 3) -> Review (Step 4)
  // eslint-disable-next-line no-unused-vars
  const canAccessSelfies = oldPhotos.length >= 1;
  // eslint-disable-next-line no-unused-vars
  const canAccessPoses = presentPhotos.length >= 1;
  // eslint-disable-next-line no-unused-vars
  const canAccessHandIn = isReadyForHandIn;

  const goToDashboard = () => {
    navigate(`/dashboard/${encodeURIComponent(userName)}`);
  };

  return (
    <div className="photo-upload-container">
      {/* Mobile-First Header & Decluttered Info */}
      <div className="mobile-view-header">
        <div className="mobile-header-text">
          <h2 className="mobile-step-title">
            Imaginary <span className="title-user-name">— {displayName}</span>
          </h2>
          <p className="mobile-step-subtitle">
            {currentStep === 'old' && 'Step 1: Upload past photos from your gallery (No timing clauses).'}
            {currentStep === 'present' && 'Step 2: Capture 6 live selfies with different backgrounds.'}
            {(currentStep === 'poses' || currentStep === 'post_a' || currentStep === 'post_b') &&
              `Step 3: Capture head poses — ${isAssignedVariationA ? 'Variation A' : 'Variation B'}. Hold still when green to auto-snap.`}
            {currentStep === 'hand_in' && 'Step 4: Final verification review & submission.'}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowWhyModal(true)}
          className="why-photos-link-btn"
          title="Learn why these photos are needed"
        >
          <span>Why do we need these photos?</span>
          <span className="why-info-badge">ⓘ</span>
        </button>
      </div>

      {/* Global Progress Bar: Completed / 10 * 100 */}
      <div className="global-progress-banner">
        <div className="global-progress-header">
          <div className="global-progress-text">
            <span className="global-progress-title">Verification Progress</span>
            <span className="global-progress-sub">
              Target: 6 Selfies + 4 Head Poses
            </span>
          </div>
          <span className={`global-progress-badge ${globalProgressPercent === 100 ? 'done' : ''}`}>
            {globalCompletedCount}/10 Tasks ({globalProgressPercent}%)
          </span>
        </div>
        <div className="global-progress-track">
          <div
            className="global-progress-fill"
            style={{ width: `${globalProgressPercent}%` }}
          />
        </div>
      </div>

      {/* Modern Stepper Progress Bar */}
      <div className="mobile-horizontal-stepper">
        <div className="stepper-connecting-bar">
          <div
            className="stepper-connecting-fill"
            style={{
              width: currentStep === 'old' ? (isHistorySatisfied ? '33%' : '0%') :
                     currentStep === 'present' ? (isSelfiesSatisfied ? '66%' : '33%') :
                     (currentStep === 'poses' || currentStep === 'post_a' || currentStep === 'post_b') ? (isPosesSatisfied ? '100%' : '66%') :
                     '100%'
            }}
          />
        </div>

        <div className="stepper-nodes-row">
          {/* Node 1: Historical (Step 1) */}
          <button
            type="button"
            className={`stepper-node-btn ${currentStep === 'old' ? 'active' : ''} ${isHistorySatisfied ? 'completed' : ''}`}
            onClick={() => setCurrentStep('old')}
          >
            <div className="stepper-node-circle">
              {isHistorySatisfied ? '✓' : '1'}
            </div>
            <span className="stepper-node-name">Historical</span>
            <span className="stepper-node-count">{oldPhotos.length}/18</span>
          </button>

          {/* Node 2: Selfies (Step 2) */}
          <button
            type="button"
            className={`stepper-node-btn ${currentStep === 'present' ? 'active' : ''} ${isSelfiesSatisfied ? 'completed' : ''}`}
            onClick={() => setCurrentStep('present')}
          >
            <div className="stepper-node-circle">
              {isSelfiesSatisfied ? '✓' : '2'}
            </div>
            <span className="stepper-node-name">Selfies</span>
            <span className="stepper-node-count">{validPresentPhotos.length}/6</span>
          </button>

          {/* Node 3: Poses (Step 3) - Locked until all 6 selfies are taken and verified */}
          <button
            type="button"
            className={`stepper-node-btn ${(currentStep === 'poses' || currentStep === 'post_a' || currentStep === 'post_b') ? 'active' : ''} ${isPosesSatisfied ? 'completed' : ''} ${!isSelfiesSatisfied ? 'locked' : ''}`}
            onClick={() => {
              if (isSelfiesSatisfied || sessionStorage.getItem('adminToken')) {
                setCurrentStep('poses');
              } else {
                toast.warning(`Please complete and verify all 6 live selfies first (${validPresentPhotos.length}/6 completed).`);
              }
            }}
            title={!isSelfiesSatisfied ? "Complete all 6 selfies to unlock Poses" : "Head Poses"}
          >
            <div className="stepper-node-circle">
              {isPosesSatisfied ? '✓' : '3'}
            </div>
            <span className="stepper-node-name">Poses ({isAssignedVariationA ? 'Var A' : 'Var B'})</span>
            <span className="stepper-node-count">{completedAssignedPoses}/4</span>
          </button>

          {/* Node 4: Review / Hand In */}
          <button
            type="button"
            className={`stepper-node-btn ${currentStep === 'hand_in' ? 'active' : ''} ${isReadyForHandIn ? 'completed' : ''}`}
            onClick={() => setCurrentStep('hand_in')}
          >
            <div className="stepper-node-circle">
              {isReadyForHandIn ? '✓' : '4'}
            </div>
            <span className="stepper-node-name">Review</span>
            <span className="stepper-node-count">{isReadyForHandIn ? 'Ready' : 'In Progress'}</span>
          </button>
        </div>
      </div>

      {error && <div className="error-message">{error}</div>}

      {/* STEP 2: PRESENT SELFIES (6-SELFIE WIREFRAME GRID) */}
      {currentStep === 'present' && (
        <div className="upload-section">
          <div className="section-intro">
            <h3>Step 2: Live Selfie Captures (6 Required)</h3>
            <p>Complete all 6 selfies below. Click each button to take a selfie. All 6 selfies are strictly required before proceeding to Head Poses.</p>
          </div>

          {/* Verified Selfies Progress Bar */}
          <div className="photo-progress">
            <div className="progress-header">
              <span>Verified Selfies: <strong>{validPresentPhotos.length} / 6</strong></span>
              <span>Target: All 6 Selfies required to unlock Poses</span>
            </div>
            <div className="progress-bar">
              <div
                className="progress-fill"
                style={{ width: `${Math.min((validPresentPhotos.length / 6) * 100, 100)}%` }}
              ></div>
            </div>
          </div>

          {/* 6 SELFIES GRID: In-place capture and detail cards */}
          <div style={{ marginTop: '1.5rem' }}>
            <div style={{ marginBottom: '1rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
              <div>
                <h4 style={{ margin: 0, fontSize: '1.15rem', fontWeight: 800, color: '#0f172a' }}>
                  📷 Step 2: 6 Required Selfies ({presentPhotos.length}/6 Captured)
                </h4>
                <p style={{ margin: '0.25rem 0 0', fontSize: '0.82rem', color: '#64748b' }}>
                  Follow each example reference below. Once taken, your photo and verification details appear directly in that slot.
                </p>
              </div>
              {presentPhotos.length > 0 && (
                <button
                  type="button"
                  onClick={() => handleRemoveAllPhotos('present')}
                  style={{ background: '#ef4444', color: 'white', border: 'none', padding: '0.45rem 0.9rem', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold', fontSize: '0.82rem' }}
                >
                  Remove All Selfies
                </button>
              )}
            </div>

            <div className="cards-grid">
              {SELFIE_TASKS.map((st, idx) => {
                const photo = presentPhotos[idx];

                if (photo) {
                  // User has taken this selfie -> Display user photo card with needed details (Image 2 style)
                  const val = photo.validation_results || {};
                  const isValid = photo.is_valid || val.is_valid;
                  const photoUrl = apiService.getPhotoUrl(photo.preview_url || photo.url || photo.id, retakeTimestamps[photo.id] || photo.uploaded_at);

                  return (
                    <div key={`${photo.id || st.id}-${retakeTimestamps[photo.id] || ''}`} className={`photo-card ${isValid ? 'card-accepted' : 'card-rejected'}`} style={{ display: 'flex', flexDirection: 'column' }}>
                      <div className="photo-preview-box">
                        <img
                          key={`selfie-img-${photo.id}-${retakeTimestamps[photo.id] || photo.uploaded_at || ''}`}
                          src={photoUrl}
                          alt={`Selfie ${idx + 1}`}
                          className="preview-img"
                          style={{ aspectRatio: '3 / 4', height: 'auto', width: '100%', objectFit: 'cover', cursor: 'pointer' }}
                          onClick={() => setSelectedImage(photoUrl)}
                        />
                        <div className={`status-pill ${isValid ? 'pill-success' : 'pill-danger'}`} style={{ position: 'absolute', top: '8px', left: '8px', right: 'auto', padding: '2px 7px', fontSize: '0.72rem', fontWeight: 700, zIndex: 5 }}>
                          {isValid ? '✓ Accepted' : '✗ Rejected'}
                        </div>
                      </div>

                      <div className="card-body" style={{ padding: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.45rem', flex: 1 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <h5 style={{ margin: 0, fontSize: '0.98rem', fontWeight: 800, color: '#0f172a' }}>Selfie #{idx + 1}</h5>
                          <span style={{ fontSize: '0.68rem', background: '#e0f2fe', color: '#0369a1', padding: '2px 6px', borderRadius: '4px', fontWeight: 700, whiteSpace: 'nowrap' }}>
                            {st.headline.split('—')[0].trim()}
                          </span>
                        </div>

                        <div className="card-actions-stack">
                          <button
                            type="button"
                            onClick={() => handleTaskCapture(st, photo.id)}
                            className="card-btn-retake"
                            title="Retake this selfie"
                          >
                            🔄 Retake Selfie
                          </button>
                          <div className="card-btn-subrow">
                            <button
                              type="button"
                              onClick={(e) => handleDownloadSingleImage(e, photo.id || photo, `selfie_${idx + 1}_hd.jpg`)}
                              className="card-btn-download"
                              title="Download high-resolution photo"
                            >
                              📥 Download
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeletePhoto(photo.id, 'present')}
                              className="card-btn-delete"
                              title="Delete this photo"
                            >
                              🗑️ Delete
                            </button>
                          </div>
                        </div>

                        <div className="checks-list">
                          <div className="check-row">
                            <span>Format:</span>
                            <span style={{ fontWeight: 700, color: '#334155' }}>
                              {getPhotoFormat(photo, val)}
                            </span>
                          </div>
                          <div className="check-row">
                            <span>EXIF Date:</span>
                            <span className={isValidExifDate(val.exif_date) ? "text-ok" : "text-bad"} style={{ fontWeight: 700 }}>
                              {formatExifDateOnly(val.exif_date)}
                            </span>
                          </div>
                          <div className="check-row">
                            <span>EXIF Time:</span>
                            <span className={isValidExifDate(val.exif_date) ? "text-ok" : "text-bad"} style={{ fontWeight: 700 }}>
                              {formatExifTimeOnly(val.exif_date)}
                            </span>
                          </div>
                          <div className="check-row">
                            <span>File size &gt;= 128KB:</span>
                            <span className={val.file_size_valid !== false ? 'text-ok' : 'text-bad'}>
                              {val.file_size_valid !== false ? '✓' : '✗'}
                            </span>
                          </div>
                          <div className="check-row">
                            <span>Eyewear:</span>
                            <span style={{ fontWeight: 600, color: val.has_glasses ? '#d97706' : '#16a34a' }}>
                              {val.has_glasses ? '👓 Glasses' : '👁️ No glasses'}
                            </span>
                          </div>
                          <div className="check-row">
                            <span>Front Facing:</span>
                            <span className={val.front_facing !== false ? 'text-ok' : 'text-bad'}>
                              {val.front_facing !== false ? '✓ Direct' : '✗ Angled'}
                            </span>
                          </div>
                          {!isValid && val.rejection_reasons && val.rejection_reasons.length > 0 && (
                            <div style={{ marginTop: '0.4rem', fontSize: '0.78rem', color: '#dc2626', background: '#fef2f2', padding: '0.3rem 0.5rem', borderRadius: '4px' }}>
                              <strong>Reason:</strong> {val.rejection_reasons.join(', ')}
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                }

                // Photo not taken yet -> Display Example Card (Image 1 style)
                const exampleUrl = getSelfieExampleUrl(idx);

                return (
                  <div key={st.id} className="photo-card" style={{ border: '2px solid #e2e8f0', background: '#ffffff' }}>
                    <div style={{ padding: '0.75rem 0.9rem', background: '#f8fafc', borderBottom: '1px solid #e2e8f0', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontSize: '0.82rem', fontWeight: 800, color: '#0369a1', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                        Selfie #{idx + 1} Example
                      </span>
                      <span style={{ fontSize: '0.72rem', background: '#e0f2fe', color: '#0369a1', padding: '2px 8px', borderRadius: '4px', fontWeight: 600 }}>
                        {st.headline}
                      </span>
                    </div>

                    <div className="photo-preview-box">
                      {exampleUrl ? (
                        <div style={{ position: 'relative', width: '100%' }}>
                          <img
                            src={exampleUrl}
                            alt={`Example Selfie ${idx + 1}`}
                            className="preview-img"
                            onClick={() => setSelectedImage(exampleUrl)}
                            style={{ cursor: 'pointer', aspectRatio: '3 / 4', height: 'auto', width: '100%', objectFit: 'cover' }}
                          />
                          <button
                            type="button"
                            onClick={() => setSelectedImage(exampleUrl)}
                            style={{
                              position: 'absolute',
                              top: '8px',
                              right: '8px',
                              background: 'rgba(15, 23, 42, 0.75)',
                              color: '#ffffff',
                              border: 'none',
                              padding: '2px 8px',
                              borderRadius: '4px',
                              fontSize: '0.72rem',
                              fontWeight: 700,
                              cursor: 'pointer',
                              zIndex: 2
                            }}
                          >
                            🔍 View
                          </button>
                          <span style={{
                            position: 'absolute',
                            bottom: '8px',
                            right: '8px',
                            background: 'rgba(15, 23, 42, 0.75)',
                            color: '#ffffff',
                            fontSize: '0.7rem',
                            fontWeight: '700',
                            padding: '2px 8px',
                            borderRadius: '4px'
                          }}>
                            Admin Example
                          </span>
                        </div>
                      ) : (
                        <div style={{
                          aspectRatio: '3 / 4',
                          width: '100%',
                          background: '#f1f5f9',
                          display: 'flex',
                          flexDirection: 'column',
                          alignItems: 'center',
                          justifyContent: 'center',
                          padding: '1.5rem',
                          boxSizing: 'border-box'
                        }}>
                          <div style={{ fontSize: '3rem', marginBottom: '0.5rem' }}>🤳</div>
                          <strong style={{ fontSize: '0.95rem', color: '#1e293b', textAlign: 'center' }}>{st.headline}</strong>
                        </div>
                      )}
                    </div>

                    <div className="card-body" style={{ padding: '1rem', display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                      <div>
                        <strong style={{ display: 'block', fontSize: '0.92rem', color: '#1e293b', marginBottom: '0.2rem' }}>
                          {st.headline}
                        </strong>
                        <p style={{ margin: 0, fontSize: '0.78rem', color: '#64748b', lineHeight: 1.4 }}>
                          {st.caption}
                        </p>
                      </div>

                      {/* Picture taking button placed at the bottom of each example photo */}
                      <button
                        type="button"
                        onClick={() => handleTaskCapture(st)}
                        disabled={!isAdminUser && selfieCooldownSeconds > 0}
                        className="btn-selfie-capture"
                        style={{ width: '100%', padding: '0.75rem 1rem', fontSize: '0.92rem', marginTop: 'auto', opacity: (!isAdminUser && selfieCooldownSeconds > 0) ? 0.65 : 1, cursor: (!isAdminUser && selfieCooldownSeconds > 0) ? 'not-allowed' : 'pointer' }}
                      >
                        {(!isAdminUser && selfieCooldownSeconds > 0) ? `⏳ Wait ${selfieCooldownSeconds}s...` : `📸 Take Selfie ${idx + 1}`}
                      </button>

                      {isAdminUser && (
                        <label className="admin-direct-upload-btn" style={{ width: '100%', textAlign: 'center' }}>
                          📁 Upload File (Admin)
                          <input
                            type="file"
                            accept="image/*,.heic,.heif"
                            style={{ display: 'none' }}
                            onChange={(e) => {
                              if (e.target.files && e.target.files[0]) {
                                handleTaskUpload(e.target.files[0], st);
                                e.target.value = '';
                              }
                            }}
                          />
                        </label>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* STEP 3: POSES (DIRECTIONAL & DIAGONAL GUIDED SEQUENCE) */}
      {(currentStep === 'poses' || currentStep === 'post_a' || currentStep === 'post_b') && (
        !isSelfiesSatisfied && !isAdminUser ? (
          <div className="upload-section" style={{ textAlign: 'center', padding: '3rem 1.5rem' }}>
            <div style={{ fontSize: '3.5rem', marginBottom: '1rem' }}>🔒</div>
            <h3 style={{ fontSize: '1.4rem', fontWeight: 800, color: '#0f172a', marginBottom: '0.75rem' }}>
              Head Poses Locked
            </h3>
            <p style={{ color: '#64748b', maxWidth: '520px', margin: '0 auto 1.5rem', lineHeight: 1.5, fontSize: '0.95rem' }}>
              You have completed <strong>{validPresentPhotos.length} of 6</strong> selfies. All 6 live selfies must be taken and biometric-verified before you can access the Head Poses variation section.
            </p>
            <button
              type="button"
              className="btn-selfie-capture"
              style={{ maxWidth: '280px', margin: '0 auto' }}
              onClick={() => setCurrentStep('present')}
            >
              📸 Go to Step 2: Complete 6 Selfies
            </button>
          </div>
        ) : (
        <div className="upload-section">
          <div className="section-intro">
            <h3>Step 3: Head Poses — {isAssignedVariationA ? 'Variation A (Cardinal Angles)' : 'Variation B (Diagonal Angles)'}</h3>
            <p>
              You are assigned <strong>{isAssignedVariationA ? 'Pose Variation A (Up, Down, Left, Right)' : 'Pose Variation B (Diagonal Angles)'}</strong>.
              Follow the real-time directional indicator. When your head angle matches, the oval turns green — hold still and the camera snaps automatically!
            </p>
          </div>

          {/* Render ONLY the assigned variation view in a responsive 2-column wireframe grid */}
          {isAssignedVariationA ? (
            <div className="pose-wireframe-grid">
              {POSE_A_TASKS.map((pt, idx) => {
                const poseDirKey = pt.arrow === '⬆️' ? 'up' : (pt.arrow === '⬇️' ? 'down' : (pt.arrow === '⬅️' ? 'left' : 'right'));
                const assignedPhoto = getPosePhoto(postAPhotos, poseDirKey, idx);
                const isCompleted = assignedPhoto && (assignedPhoto.is_valid || assignedPhoto.validation_results?.is_valid);
                const photoUrl = assignedPhoto ? apiService.getPhotoUrl(assignedPhoto.preview_url || assignedPhoto.url || assignedPhoto.id, retakeTimestamps[assignedPhoto.id] || assignedPhoto.uploaded_at) : null;
                const val = assignedPhoto?.validation_results || {};
                const poseExampleUrl = getPoseExampleUrl(true, poseDirKey);

                return (
                  <div key={pt.id} className="pose-grid-item">
                    <div className="pose-box-frame">
                      <div className="pose-box-header">
                        <h4>{pt.arrow} Pose {idx + 1}: {pt.headline}</h4>
                        <span className={`pose-box-status-tag ${isCompleted ? 'accepted' : 'pending'}`}>
                          {isCompleted ? '✓ Accepted' : 'Pending Capture'}
                        </span>
                      </div>

                      <div className="pose-box-body">
                        {isCompleted && photoUrl ? (
                          <div style={{ width: '100%', textAlign: 'center' }}>
                            <img
                              key={`pose-a-img-${assignedPhoto.id}-${retakeTimestamps[assignedPhoto.id] || assignedPhoto.uploaded_at || ''}`}
                              src={photoUrl}
                              alt={`Pose ${idx + 1}`}
                              className="pose-captured-preview-img"
                              onClick={() => setSelectedImage(photoUrl)}
                            />
                            <div style={{ marginTop: '0.65rem', fontSize: '0.82rem', color: '#334155', textAlign: 'left', background: '#f8fafc', padding: '0.5rem 0.75rem', borderRadius: '6px', border: '1px solid #e2e8f0' }}>
                              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.25rem' }}>
                                <span>EXIF Date:</span>
                                <strong style={{ color: isValidExifDate(val.exif_date) ? '#15803d' : '#dc2626' }}>
                                  {isValidExifDate(val.exif_date) ? formatExifDateOnly(val.exif_date) : 'EXIF Not Found'}
                                </strong>
                              </div>
                              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.25rem' }}>
                                <span>EXIF Time:</span>
                                <strong style={{ color: isValidExifDate(val.exif_date) ? '#15803d' : '#64748b' }}>
                                  {isValidExifDate(val.exif_date) ? formatExifTimeOnly(val.exif_date) : '-'}
                                </strong>
                              </div>
                              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                                <span>Detected:</span>
                                <strong>{val.detected_pose || 'MATCHED'}</strong>
                              </div>
                            </div>
                          </div>
                        ) : (
                          <div style={{ width: '100%', textAlign: 'center' }}>
                            <div style={{ position: 'relative', width: '100%' }}>
                              <img
                                src={poseExampleUrl || "/variation_a_guide.jpg"}
                                alt={`Pose ${idx + 1} Guidance`}
                                className="pose-sample-preview-img"
                                onClick={() => setSelectedImage(poseExampleUrl || "/variation_a_guide.jpg")}
                                style={{ cursor: 'pointer' }}
                              />
                              {poseExampleUrl && (
                                <span style={{
                                  position: 'absolute',
                                  bottom: '8px',
                                  right: '8px',
                                  background: 'rgba(15, 23, 42, 0.75)',
                                  color: '#ffffff',
                                  fontSize: '0.7rem',
                                  fontWeight: '700',
                                  padding: '2px 8px',
                                  borderRadius: '4px',
                                  letterSpacing: '0.03em'
                                }}>
                                  Admin Example
                                </span>
                              )}
                            </div>
                            <p style={{ margin: '0.5rem 0 0 0', fontSize: '0.85rem', color: '#64748b' }}>
                              {pt.caption}
                            </p>
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="pose-capture-btn-wrap">
                      <button
                        type="button"
                        onClick={() => handleTaskCapture(pt, assignedPhoto?.id)}
                        disabled={!isCompleted && !isAdminUser && selfieCooldownSeconds > 0}
                        className={`btn-pose-capture ${isCompleted ? 'retake' : ''}`}
                        style={{ opacity: (!isCompleted && !isAdminUser && selfieCooldownSeconds > 0) ? 0.65 : 1, cursor: (!isCompleted && !isAdminUser && selfieCooldownSeconds > 0) ? 'not-allowed' : 'pointer' }}
                      >
                        {isCompleted
                          ? '🔄 Retake Pose Photo'
                          : ((!isAdminUser && selfieCooldownSeconds > 0)
                            ? `⏳ Wait ${selfieCooldownSeconds}s...`
                            : `📸 Capture Photo for Pose ${idx + 1}`)}
                      </button>

                      {/* Admin Direct File Upload Option */}
                      {isAdminUser && (
                        <label className="admin-direct-upload-btn" title="Admin: Upload image file directly">
                          📁 Upload
                          <input
                            type="file"
                            accept="image/*,.heic,.heif"
                            style={{ display: 'none' }}
                            onChange={(e) => {
                              if (e.target.files && e.target.files[0]) {
                                handleTaskUpload(e.target.files[0], pt);
                                e.target.value = '';
                              }
                            }}
                          />
                        </label>
                      )}

                      {isCompleted && (
                        <button
                          type="button"
                          onClick={() => handleDeletePhoto(assignedPhoto.id, 'post_a')}
                          className="delete-photo-btn"
                          style={{ padding: '0.75rem 1rem', fontSize: '0.9rem' }}
                        >
                          🗑️ Delete
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div>
              {/* TOP SECTION: Example Poses Reference Grid (Variation B - Diagonal) */}
              <div style={{ marginTop: '1.5rem' }}>
                <div style={{ marginBottom: '1rem' }}>
                  <h4 style={{ margin: 0, fontSize: '1.15rem', fontWeight: 800, color: '#0f172a' }}>
                    🧭 Example Reference Poses (Variation B • 4 Diagonal Angles)
                  </h4>
                  <p style={{ margin: '0.25rem 0 0', fontSize: '0.82rem', color: '#64748b' }}>
                    Tilt and turn your head toward each diagonal angle shown in the guides. Click the capture button below each example to capture that pose.
                  </p>
                </div>

                <div className="cards-grid pose-variation-grid">
                  {POSE_B_TASKS.map((pt, idx) => {
                    const poseDirKey = pt.arrow === '↖️' ? 'up_left' : (pt.arrow === '↗️' ? 'up_right' : (pt.arrow === '↙️' ? 'down_left' : 'down_right'));
                    const poseExampleUrl = getPoseExampleUrl(false, poseDirKey);

                    return (
                      <div key={pt.id} className="photo-card" style={{ border: '2px solid #e2e8f0', background: '#ffffff', display: 'flex', flexDirection: 'column' }}>
                        <div style={{ padding: '0.6rem 0.75rem', background: '#f8fafc', borderBottom: '1px solid #e2e8f0', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.25rem' }}>
                          <span style={{ fontSize: '0.8rem', fontWeight: 800, color: '#0369a1', textTransform: 'uppercase', letterSpacing: '0.02em', whiteSpace: 'nowrap' }}>
                            {pt.arrow} Pose #{idx + 5}
                          </span>
                          <span style={{ fontSize: '0.68rem', background: '#e0f2fe', color: '#0369a1', padding: '2px 6px', borderRadius: '4px', fontWeight: 700, whiteSpace: 'nowrap' }}>
                            {pt.headline.split(':')[0]}
                          </span>
                        </div>

                        <div className="photo-preview-box">
                          <div style={{ position: 'relative', width: '100%' }}>
                            <img
                              src={poseExampleUrl || "/variation_b_guide.jpg"}
                              alt={`Pose ${idx + 5} Guidance`}
                              className="preview-img"
                              onClick={() => setSelectedImage(poseExampleUrl || "/variation_b_guide.jpg")}
                              style={{ cursor: 'pointer', aspectRatio: '3 / 4', height: 'auto', width: '100%', objectFit: 'cover' }}
                            />
                            <span style={{
                              position: 'absolute',
                              bottom: '8px',
                              right: '8px',
                              background: 'rgba(15, 23, 42, 0.75)',
                              color: '#ffffff',
                              fontSize: '0.68rem',
                              fontWeight: '700',
                              padding: '2px 7px',
                              borderRadius: '4px'
                            }}>
                              {poseExampleUrl ? 'Admin Example' : 'Pose Guide'}
                            </span>
                          </div>
                        </div>

                        <div className="card-body" style={{ padding: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.5rem', flex: 1 }}>
                          <div style={{ minHeight: '58px' }}>
                            <strong style={{ display: 'block', fontSize: '0.82rem', color: '#1e293b', marginBottom: '0.2rem', lineHeight: 1.3 }}>
                              {pt.headline}
                            </strong>
                            <p style={{ margin: 0, fontSize: '0.72rem', color: '#64748b', lineHeight: 1.35 }}>
                              {pt.caption}
                            </p>
                          </div>

                          {/* Picture Taking Button placed at the bottom of each pose example */}
                          <button
                            type="button"
                            onClick={() => handleTaskCapture(pt)}
                            disabled={!isAdminUser && selfieCooldownSeconds > 0}
                            className="btn-pose-capture"
                            style={{ width: '100%', padding: '0.55rem 0.5rem', fontSize: '0.82rem', fontWeight: 700, marginTop: 'auto', whiteSpace: 'nowrap', opacity: (!isAdminUser && selfieCooldownSeconds > 0) ? 0.65 : 1, cursor: (!isAdminUser && selfieCooldownSeconds > 0) ? 'not-allowed' : 'pointer' }}
                          >
                            {(!isAdminUser && selfieCooldownSeconds > 0) ? `⏳ Wait ${selfieCooldownSeconds}s...` : `📸 Capture Pose ${idx + 5}`}
                          </button>

                          {isAdminUser && (
                            <label className="admin-direct-upload-btn" style={{ width: '100%', textAlign: 'center', padding: '0.35rem 0.5rem', fontSize: '0.74rem' }}>
                              📁 Upload File (Admin)
                              <input
                                type="file"
                                accept="image/*,.heic,.heif"
                                style={{ display: 'none' }}
                                onChange={(e) => {
                                  if (e.target.files && e.target.files[0]) {
                                    handleTaskUpload(e.target.files[0], pt);
                                    e.target.value = '';
                                  }
                                }}
                              />
                            </label>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* VISUAL SEPARATION DIVIDER */}
              <div style={{
                margin: '3rem 0 2rem',
                borderTop: '2px dashed #cbd5e1',
                position: 'relative',
                textAlign: 'center'
              }}>
                <span style={{
                  position: 'relative',
                  top: '-13px',
                  background: '#f8fafc',
                  padding: '0.25rem 1.25rem',
                  color: '#475569',
                  fontSize: '0.85rem',
                  fontWeight: 800,
                  textTransform: 'uppercase',
                  letterSpacing: '0.06em',
                  borderRadius: '9999px',
                  border: '1px solid #cbd5e1'
                }}>
                  ⬇️ Uploaded Pose Photos ({postBPhotos.length}/4) ⬇️
                </span>
              </div>

              {/* BOTTOM SECTION: Uploaded Pose Photos Grid */}
              <div className="photo-inspection-section">
                <div className="inspection-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
                  <div>
                    <h4 style={{ margin: 0, fontSize: '1.25rem', fontWeight: 800, color: '#0f172a' }}>
                      Uploaded Pose Photos ({postBPhotos.length})
                    </h4>
                    <p style={{ margin: '0.25rem 0 0', fontSize: '0.82rem', color: '#64748b' }}>
                      Captured head poses appear here. Use <strong>Retake</strong> or <strong>Delete</strong> on any card as needed.
                    </p>
                  </div>
                  {postBPhotos.length > 0 && (
                    <button
                      type="button"
                      onClick={() => handleRemoveAllPhotos('post_b')}
                      style={{ background: '#ef4444', color: 'white', border: 'none', padding: '0.45rem 0.9rem', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold', fontSize: '0.82rem' }}
                    >
                      Remove All
                    </button>
                  )}
                </div>

                {postBPhotos.length === 0 ? (
                  <div style={{
                    padding: '2.5rem 1.5rem',
                    textAlign: 'center',
                    background: '#ffffff',
                    border: '2px dashed #cbd5e1',
                    borderRadius: '14px',
                    color: '#64748b'
                  }}>
                    <div style={{ fontSize: '2.5rem', marginBottom: '0.5rem' }}>🧭</div>
                    <div style={{ fontSize: '1rem', fontWeight: 700, color: '#334155' }}>No pose photos captured yet</div>
                    <div style={{ fontSize: '0.85rem', marginTop: '0.25rem' }}>
                      Click the <strong>"📸 Capture Photo"</strong> button under any pose example above to begin.
                    </div>
                  </div>
                ) : (
                  <div className="cards-grid pose-variation-grid">
                    {postBPhotos.map((photo, index) => {
                      const val = photo.validation_results || {};
                      const isValid = photo.is_valid || val.is_valid;
                      const photoUrl = apiService.getPhotoUrl(photo.preview_url || photo.url || photo.id, retakeTimestamps[photo.id] || photo.uploaded_at);
                      const matchingTask = POSE_B_TASKS[index] || POSE_B_TASKS[0];

                      return (
                        <div key={`${photo.id || index}-${retakeTimestamps[photo.id] || ''}`} className={`photo-card ${isValid ? 'card-accepted' : 'card-rejected'}`} style={{ display: 'flex', flexDirection: 'column' }}>
                          <div className="photo-preview-box">
                            <img
                              key={`pose-b-img-${photo.id}-${retakeTimestamps[photo.id] || photo.uploaded_at || ''}`}
                              src={photoUrl}
                              alt={`Pose upload ${index + 5}`}
                              className="preview-img"
                              style={{ aspectRatio: '3 / 4', height: 'auto', width: '100%', objectFit: 'cover', cursor: 'pointer' }}
                              onClick={() => setSelectedImage(photoUrl)}
                            />
                            <div className={`status-pill ${isValid ? 'pill-success' : 'pill-danger'}`} style={{ position: 'absolute', top: '8px', left: '8px', right: 'auto', padding: '2px 7px', fontSize: '0.72rem', fontWeight: 700, zIndex: 5 }}>
                              {isValid ? '✓ Accepted' : '✗ Rejected'}
                            </div>
                          </div>

                          <div className="card-body" style={{ padding: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.45rem', flex: 1 }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                              <h5 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 800, color: '#0f172a' }}>Pose #{index + 5}</h5>
                              <span style={{ fontSize: '0.68rem', background: '#e0f2fe', color: '#0369a1', padding: '2px 6px', borderRadius: '4px', fontWeight: 700, whiteSpace: 'nowrap' }}>
                                {(val.detected_pose || matchingTask?.headline?.split(':')[0] || 'MATCHED').toUpperCase()}
                              </span>
                            </div>

                            <div className="card-actions-stack">
                              <button
                                type="button"
                                onClick={() => handleTaskCapture(matchingTask, photo.id)}
                                className="card-btn-retake"
                                title="Retake this pose"
                              >
                                🔄 Retake Pose
                              </button>
                              <div className="card-btn-subrow">
                                <button
                                  type="button"
                                  onClick={(e) => handleDownloadSingleImage(e, photo.id || photo, `pose_${index + 5}_hd.jpg`)}
                                  className="card-btn-download"
                                  title="Download high-resolution photo"
                                >
                                  📥 Download
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDeletePhoto(photo.id, 'post_b')}
                                  className="card-btn-delete"
                                  title="Delete this photo"
                                >
                                  🗑️ Delete
                                </button>
                              </div>
                            </div>

                            <div className="checks-list" style={{ fontSize: '0.76rem', display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                              <div className="check-row" style={{ padding: '0.2rem 0', fontSize: '0.76rem' }}>
                                <span>Detected:</span>
                                <strong style={{ color: '#0369a1', whiteSpace: 'nowrap' }}>{(val.detected_pose || 'MATCHED').toUpperCase()}</strong>
                              </div>
                              <div className="check-row" style={{ padding: '0.2rem 0', fontSize: '0.76rem' }}>
                                <span>EXIF Date:</span>
                                <strong className={isValidExifDate(val.exif_date) ? "text-ok" : "text-bad"} style={{ whiteSpace: 'nowrap' }}>
                                  {isValidExifDate(val.exif_date) ? formatExifDateOnly(val.exif_date) : 'EXIF Not Found'}
                                </strong>
                              </div>
                              <div className="check-row" style={{ padding: '0.2rem 0', fontSize: '0.76rem' }}>
                                <span>EXIF Time:</span>
                                <strong className={isValidExifDate(val.exif_date) ? "text-ok" : "text-bad"} style={{ whiteSpace: 'nowrap' }}>
                                  {isValidExifDate(val.exif_date) ? formatExifTimeOnly(val.exif_date) : '-'}
                                </strong>
                              </div>
                              <div className="check-row" style={{ padding: '0.2rem 0', fontSize: '0.76rem' }}>
                                <span>Size &gt;= 128KB:</span>
                                <span className={val.file_size_valid !== false ? 'text-ok' : 'text-bad'} style={{ fontWeight: 700 }}>
                                  {val.file_size_valid !== false ? '✓' : '✗'}
                                </span>
                              </div>
                              {!isValid && val.rejection_reasons && val.rejection_reasons.length > 0 && (
                                <div style={{ marginTop: '0.35rem', fontSize: '0.72rem', color: '#dc2626', background: '#fef2f2', padding: '0.3rem 0.45rem', borderRadius: '4px', lineHeight: 1.25 }}>
                                  <strong>Reason:</strong> {val.rejection_reasons.join(', ')}
                                </div>
                              )}
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* End of Head Poses */}
        </div>
        )
      )}

      {/* STEP 1: HISTORICAL PHOTOS (FIRST STEP - NO RESTRICTIVE CLAUSES) */}
      {currentStep === 'old' && (
        <div className="upload-section">
          <div className="section-intro">
            <h3>Step 1: Historical Photos</h3>
            <p>Upload at least 18 genuine historical photos from your device gallery. <strong>Each photo must have a unique capture date</strong>—photos taken on the same date will be flagged under the duplicate date clause.</p>
          </div>

          {/* Simple Gallery Upload Box - No Clauses */}
          <div className="file-upload">
            <label
              className={`file-upload-label mobile-upload-dropzone ${isDragging ? 'drag-active' : ''}`}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={(e) => handleDrop(e, handleOldPhotosUpload)}
            >
              <div className="upload-camera-badge" style={{ background: '#eff6ff', color: '#2563eb', border: '1px solid #bfdbfe' }}>
                <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                  <polyline points="17 8 12 3 7 8" />
                  <line x1="12" y1="3" x2="12" y2="15" />
                </svg>
              </div>
              <span className="upload-primary-text">Select historical photos from your gallery</span>
              <span className="upload-subtext">Original camera photos & scans • Min 3 photos required • Unique dates required</span>
              <input
                type="file"
                multiple
                accept="image/*,.heic,.heif"
                onChange={handleOldPhotosUpload}
                disabled={loading}
                className="file-input"
              />
            </label>
          </div>

          {(hasDuplicateHistoricalDates || duplicateDateWarning) && (
            <div className="warning-banner" style={{ marginTop: '1rem', padding: '0.85rem 1rem', background: '#fffbeb', border: '1px solid #fde68a', borderRadius: '10px', color: '#92400e', display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#b45309" strokeWidth="2.2"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" /><line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" /></svg>
              <div>
                <strong>Same Date Notice:</strong> Two or more historical photos share the same EXIF capture date.
              </div>
            </div>
          )}

          {/* Historical Photos Inspection Grid */}
          {oldPhotos.length > 0 && (
            <div className="photo-inspection-section" style={{ marginTop: '2rem' }}>
              <div className="inspection-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <h4>Uploaded Historical Photos ({oldPhotos.length})</h4>
                <button
                  type="button"
                  onClick={() => handleRemoveAllPhotos('old')}
                  style={{ background: '#ef4444', color: 'white', border: 'none', padding: '0.4rem 0.8rem', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold', fontSize: '0.8rem' }}
                >
                  Remove All
                </button>
              </div>

              <div className="cards-grid">
                {oldPhotos.map((photo, index) => {
                  const val = photo.validation_results || {};
                  const photoUrl = apiService.getPhotoUrl(photo.preview_url || photo.url || photo.id, retakeTimestamps[photo.id] || photo.uploaded_at);
                  const hasMissingExifReason = Boolean(
                    val.rejection_reasons?.some(r =>
                      typeof r === 'string' && (
                        r.toLowerCase().includes('missing actual date') ||
                        r.toLowerCase().includes('missing exif') ||
                        r.toLowerCase().includes('no digital exif') ||
                        r.toLowerCase().includes('exif date is missing')
                      )
                    ) || val.metadata_status === 'missing' || val.metadata_status === 'metadata_missing'
                  );
                  const hasAuthenticExif = Boolean(isValidExifDate(val.exif_date) && !hasMissingExifReason);
                  const rawDate = hasAuthenticExif ? val.exif_date : null;
                  const normDate = rawDate ? String(rawDate).trim().split(' ')[0].replace(/[-/]/g, ':') : null;
                  const isDuplicateDate = Boolean(
                    normDate && historicalDateCounts[normDate] > 1
                  );
                  const isValid = (photo.is_valid || val.is_valid) && hasAuthenticExif;

                  return (
                    <div key={`${photo.id || index}-${retakeTimestamps[photo.id] || ''}`} className={`photo-card ${isValid ? 'card-accepted' : 'card-rejected'}`}>
                      <div className="photo-preview-box">
                        <img
                          key={`hist-img-${photo.id}-${retakeTimestamps[photo.id] || photo.uploaded_at || ''}`}
                          src={photoUrl}
                          alt={`Historical #${index + 1}`}
                          className="preview-img"
                          onClick={() => setSelectedImage(photoUrl)}
                        />
                        <div className={`status-pill ${isValid ? 'pill-success' : 'pill-danger'}`}>
                          {isValid ? '✅ Accepted' : '❌ Rejected'}
                        </div>
                      </div>
                      <div className="card-body">
                        <div className="card-title-row">
                          <h5 className="card-photo-title">Photo #{index + 1}</h5>
                          <span className={`card-status-mini-tag ${hasAuthenticExif ? 'tag-valid' : 'tag-invalid'}`}>
                            {hasAuthenticExif ? '✓ Valid EXIF' : 'No EXIF'}
                          </span>
                        </div>
                        <div className="checks-list">
                          <div className="check-row">
                            <span className="check-label">Format:</span>
                            <span style={{ fontWeight: 700, color: '#334155' }}>
                              {getPhotoFormat(photo, val)}
                            </span>
                          </div>
                          <div className="check-row">
                            <span className="check-label">EXIF Date:</span>
                            <span className={hasAuthenticExif ? "text-ok" : "text-bad"} style={{ fontWeight: 700 }}>
                              {hasAuthenticExif ? formatExifDateOnly(val.exif_date) : 'EXIF Not Found'}
                            </span>
                          </div>
                          <div className="check-row">
                            <span className="check-label">EXIF Time:</span>
                            <span className={hasAuthenticExif ? "text-ok" : "text-bad"} style={{ fontWeight: 700 }}>
                              {hasAuthenticExif ? formatExifTimeOnly(val.exif_date) : '-'}
                            </span>
                          </div>
                          <div className="check-row">
                            <span className="check-label">Date Clause:</span>
                            <span className={hasAuthenticExif ? (isDuplicateDate ? '' : 'text-ok') : 'text-bad'} style={{ fontWeight: 700, color: isDuplicateDate ? '#d97706' : undefined }}>
                              {isDuplicateDate ? '⚠️ Same Date' : (hasAuthenticExif ? '✓ Unique' : 'EXIF Not Found')}
                            </span>
                          </div>
                          <div className="check-row">
                            <span className="check-label">File size &gt;= 128KB:</span>
                            <span className={val.file_size_valid ? 'text-ok' : 'text-bad'}>
                              {val.file_size_valid ? '✓' : '✗'}
                            </span>
                          </div>
                          <div className="check-row">
                            <span className="check-label">Subjects detected:</span>
                            <span className={val.subjects_detected > 0 ? 'text-ok' : 'text-bad'}>
                              {val.subjects_detected ?? 1}
                            </span>
                          </div>
                          <div className="check-row">
                            <span className="check-label">Eyes visible:</span>
                            <span className={val.eyes_visible ? 'text-ok' : 'text-bad'}>
                              {val.eyes_visible ? '✓' : '✗'}
                            </span>
                          </div>
                          {isAdminUser && sessionStorage.getItem('adminRole') !== 'viewer' && (val.approved_duplicate_match || photo.validation_results?.approved_duplicate_match) && (
                            <div style={{
                              marginTop: '0.45rem',
                              fontSize: '0.75rem',
                              color: '#991b1b',
                              background: '#fef2f2',
                              border: '1px solid #f87171',
                              padding: '0.4rem 0.6rem',
                              borderRadius: '4px',
                              lineHeight: 1.35
                            }}>
                              <div style={{ fontWeight: 700 }}>
                                ⚠️ Duplicate of Approved Candidate #{(val.approved_duplicate_match || photo.validation_results?.approved_duplicate_match).matched_user_id}
                              </div>
                              <div style={{ color: '#b91c1c', fontSize: '0.72rem', marginTop: '2px' }}>
                                Candidate: {(val.approved_duplicate_match || photo.validation_results?.approved_duplicate_match).matched_user_name || 'Approved User'}
                              </div>
                              <div style={{ color: '#7f1d1d', fontSize: '0.68rem', marginTop: '1px' }}>
                                [{(val.approved_duplicate_match || photo.validation_results?.approved_duplicate_match).match_type}]
                              </div>
                            </div>
                          )}
                          {isDuplicateDate && (
                            <div style={{ marginTop: '0.4rem', fontSize: '0.78rem', color: '#b45309', background: '#fffbeb', border: '1px solid #fde68a', padding: '0.35rem 0.6rem', borderRadius: '4px' }}>
                              <strong>⚠️ Same Date:</strong> Another historical photo shares this EXIF date ({normDate ? normDate.replace(/:/g, '-') : ''}).
                            </div>
                          )}
                          {(() => {
                            const filteredReasons = (val.rejection_reasons || []).filter(r => {
                              if (typeof r !== 'string') return false;
                              if (r.toLowerCase().includes('duplicate date')) return false;
                              return true;
                            });
                            if (!isValid && filteredReasons.length > 0) {
                              return (
                                <div style={{ marginTop: '0.4rem', fontSize: '0.78rem', color: '#dc2626', background: '#fef2f2', padding: '0.3rem 0.5rem', borderRadius: '4px' }}>
                                  <strong>Reason:</strong> {filteredReasons.join(', ')}
                                </div>
                              );
                            }
                            return null;
                          })()}
                        </div>

                        <div className="card-btn-subrow card-footer-actions">
                          <button
                            type="button"
                            onClick={(e) => handleDownloadSingleImage(e, photo.id || photo, `historical_${index + 1}_hd.jpg`)}
                            className="card-btn-download"
                            title="Download high-resolution photo"
                          >
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
                              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                              <polyline points="7 10 12 15 17 10" />
                              <line x1="12" y1="15" x2="12" y2="3" />
                            </svg>
                            <span>Download</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeletePhoto(photo.id, 'old')}
                            className="card-btn-delete"
                            title="Delete this photo"
                          >
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
                              <polyline points="3 6 5 6 21 6" />
                              <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
                            </svg>
                            <span>Delete</span>
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* STEP 4: REVIEW & HAND IN */}
      {currentStep === 'hand_in' && (
        <div className="upload-section">
          <div className="section-intro">
            <h3>Step 4: Verification Review & Submission</h3>
            <p>Review your submitted photos and complete package verification.</p>
          </div>

          <div className="summary-status-card" style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: '14px', padding: '1.25rem', marginBottom: '1.5rem' }}>
            <h4 style={{ margin: '0 0 1rem 0', color: '#0f172a' }}>Submission Readiness</h4>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span>1. Historical Photos (Min 3):</span>
                <strong style={{ color: isHistorySatisfied ? '#16a34a' : '#ef4444' }}>
                  {isHistorySatisfied ? `✓ ${oldPhotos.length} Uploaded` : `${oldPhotos.length}/3`}
                </strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span>2. Present Selfies (All 6 Required):</span>
                <strong style={{ color: isSelfiesSatisfied ? '#16a34a' : '#ef4444' }}>
                  {isSelfiesSatisfied ? '✓ Ready' : `${validPresentPhotos.length}/6`}
                </strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span>3. Head Poses (Target 4, Min 2):</span>
                <strong style={{ color: isPosesSatisfied ? '#16a34a' : '#ef4444' }}>
                  {isPosesSatisfied ? '✓ Ready' : `${completedAssignedPoses}/2`}
                </strong>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Sticky Bottom Navigation Footer */}
      <div className="sticky-mobile-footer">
        <div className="sticky-footer-inner">
          <div className="sticky-helper-text">
            {currentStep === 'old' && (
              isHistorySatisfied ? (
                <span className="hint-success">✅ {oldPhotos.length} historical photos uploaded</span>
              ) : (
                <span className="hint-pending">📸 Step 1: Upload past photos from your gallery ({oldPhotos.length}/3 required)</span>
              )
            )}
            {currentStep === 'present' && (
              isSelfiesSatisfied ? (
                <span className="hint-success">✅ All 6 selfies verified! Ready to proceed to Head Poses.</span>
              ) : (
                <span className="hint-pending">🤳 Step 2: Complete all 6 selfies to unlock Poses ({validPresentPhotos.length}/6 verified)</span>
              )
            )}
            {(currentStep === 'poses' || currentStep === 'post_a' || currentStep === 'post_b') && (
              isPosesSatisfied ? (
                <span className="hint-success">✅ {completedAssignedPoses} poses verified</span>
              ) : (
                <span className="hint-pending">📐 Step 3: Complete required head poses ({completedAssignedPoses}/2 min required)</span>
              )
            )}
            {currentStep === 'hand_in' && (
              isReadyForHandIn ? (
                <span className="hint-success">🎉 All verification requirements satisfied!</span>
              ) : (
                <span className="hint-warning">⚠️ Complete remaining required items above</span>
              )
            )}
          </div>

          <div className="sticky-dual-btn-group">
            {/* Back Button */}
            {currentStep !== 'old' && (
              <button
                type="button"
                className="sticky-action-btn secondary-btn"
                onClick={() => {
                  if (currentStep === 'present') setCurrentStep('old');
                  else if (currentStep === 'poses' || currentStep === 'post_a' || currentStep === 'post_b') setCurrentStep('present');
                  else if (currentStep === 'hand_in') setCurrentStep('poses');
                }}
              >
                ← Back
              </button>
            )}

            {/* Step 1: Historical forward button */}
            {currentStep === 'old' && (
              <button
                type="button"
                className="sticky-action-btn primary-btn"
                onClick={() => setCurrentStep('present')}
              >
                <span>Continue to Live Selfies</span>
                <span className="btn-chevron">→</span>
              </button>
            )}

            {/* Step 2: Selfies forward button - Requires all 6 selfies */}
            {currentStep === 'present' && (
              <button
                type="button"
                className={`sticky-action-btn primary-btn ${!isSelfiesSatisfied && !sessionStorage.getItem('adminToken') ? 'disabled-btn' : ''}`}
                onClick={() => {
                  if (isSelfiesSatisfied || sessionStorage.getItem('adminToken')) {
                    setCurrentStep('poses');
                  } else {
                    toast.warning(`Please complete all 6 live selfies to proceed to Head Poses (${validPresentPhotos.length}/6 verified).`);
                  }
                }}
                disabled={!isSelfiesSatisfied && !sessionStorage.getItem('adminToken')}
                style={!isSelfiesSatisfied && !sessionStorage.getItem('adminToken') ? { opacity: 0.5, cursor: 'not-allowed' } : {}}
              >
                <span>Continue to Head Poses ({validPresentPhotos.length}/6)</span>
                <span className="btn-chevron">→</span>
              </button>
            )}

            {/* Step 3: Poses forward button */}
            {(currentStep === 'poses' || currentStep === 'post_a' || currentStep === 'post_b') && (
              <button
                type="button"
                className="sticky-action-btn primary-btn"
                onClick={() => setCurrentStep('hand_in')}
              >
                <span>Review Submission</span>
                <span className="btn-chevron">→</span>
              </button>
            )}

            {/* Step 4: Finalize button */}
            {currentStep === 'hand_in' && (
              <button
                type="button"
                className="sticky-action-btn primary-btn submit-btn"
                onClick={goToDashboard}
                disabled={!isReadyForHandIn}
              >
                <span>Finalize & Submit</span>
                <span className="btn-chevron">✓</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Unified High-Assurance Live Capture Modal */}
      <LiveCaptureModal
        isOpen={showCamera}
        onClose={() => {
          setShowCamera(false);
          setActiveTaskForCamera(null);
          setReplacingPhotoId(null);
        }}
        onCapture={async (file) => {
          const task = activeTaskForCamera || (
            currentStep === 'present'
              ? SELFIE_TASKS[activeSelfieIndex]
              : (isAssignedVariationB ? POSE_B_TASKS[activePoseBIndex] : POSE_A_TASKS[activePoseAIndex])
          );
          if (task.stage === 'Present_Neutral') {
            if (replacingPhotoId) {
              const currentReplacingId = replacingPhotoId;
              try {
                setLoading(true);
                // Instant optimistic preview so the new photo is visible immediately
                const localBlobUrl = URL.createObjectURL(file);
                setPresentPhotos(prev => prev.map(p => {
                  if (p.id === currentReplacingId) {
                    return { ...p, preview_url: localBlobUrl, url: localBlobUrl };
                  }
                  return p;
                }));

                setUploadModal({
                  isOpen: true,
                  title: "Replacing & Re-validating Selfie",
                  stage: "present",
                  current: 1,
                  total: 1,
                  fileName: file.name,
                  percent: 30,
                  phase: 1
                });
                const p2 = setTimeout(() => setUploadModal(prev => prev.isOpen ? { ...prev, phase: 2, percent: 70 } : prev), 220);
                const replaceRes = await apiService.replacePhoto(currentReplacingId, file);
                clearTimeout(p2);
                setUploadModal(prev => ({ ...prev, percent: 100, phase: 3 }));
                
                // Track retake timestamp for cache busting
                setRetakeTimestamps(prev => ({ ...prev, [currentReplacingId]: Date.now() }));

                // Update photo in state with verified backend data
                if (replaceRes && replaceRes.validation_results) {
                  setPresentPhotos(prev => prev.map(p => {
                    if (p.id === currentReplacingId) {
                      return {
                        ...p,
                        url: replaceRes.url || p.url,
                        preview_url: null,
                        is_valid: replaceRes.is_valid,
                        validation_results: replaceRes.validation_results,
                        uploaded_at: replaceRes.uploaded_at || new Date().toISOString()
                      };
                    }
                    return p;
                  }));
                }

                await loadUserPhotos();
              } catch (err) {
                console.error("Replace selfie error:", err);
                toast.error("Failed to retake selfie. Please try again.");
                await loadUserPhotos();
              } finally {
                setLoading(false);
                setReplacingPhotoId(null);
                setTimeout(() => setUploadModal(prev => ({ ...prev, isOpen: false })), 300);
              }
            } else {
              await uploadPresentPhotos([file]);
              setSelfieCooldownSeconds(60);
              setActiveSelfieIndex(prev => Math.min(5, prev + 1));
            }
          } else if (task.stage === 'Pose_Variation_A') {
            if (replacingPhotoId) {
              const currentReplacingId = replacingPhotoId;
              try {
                setLoading(true);
                const localBlobUrl = URL.createObjectURL(file);
                setPostAPhotos(prev => prev.map(p => (p.id === currentReplacingId ? { ...p, preview_url: localBlobUrl, url: localBlobUrl } : p)));
                const replaceRes = await apiService.replacePhoto(currentReplacingId, file);
                setRetakeTimestamps(prev => ({ ...prev, [currentReplacingId]: Date.now() }));
                if (replaceRes && replaceRes.validation_results) {
                  setPostAPhotos(prev => prev.map(p => (p.id === currentReplacingId ? { ...p, url: replaceRes.url || p.url, preview_url: null, is_valid: replaceRes.is_valid, validation_results: replaceRes.validation_results, uploaded_at: replaceRes.uploaded_at || new Date().toISOString() } : p)));
                }
                await loadUserPhotos();
              } catch (err) {
                console.error("Replace pose A error:", err);
                toast.error("Failed to retake pose photo. Please try again.");
                await loadUserPhotos();
              } finally {
                setLoading(false);
                setReplacingPhotoId(null);
              }
            } else {
              await uploadPostAPhotos([file]);
              if (!Boolean(sessionStorage.getItem('adminToken'))) {
                setSelfieCooldownSeconds(60);
              }
              setActivePoseAIndex(prev => Math.min(3, prev + 1));
            }
          } else if (task.stage === 'Pose_Variation_B') {
            if (replacingPhotoId) {
              const currentReplacingId = replacingPhotoId;
              try {
                setLoading(true);
                const localBlobUrl = URL.createObjectURL(file);
                setPostBPhotos(prev => prev.map(p => (p.id === currentReplacingId ? { ...p, preview_url: localBlobUrl, url: localBlobUrl } : p)));
                const replaceRes = await apiService.replacePhoto(currentReplacingId, file);
                setRetakeTimestamps(prev => ({ ...prev, [currentReplacingId]: Date.now() }));
                if (replaceRes && replaceRes.validation_results) {
                  setPostBPhotos(prev => prev.map(p => (p.id === currentReplacingId ? { ...p, url: replaceRes.url || p.url, preview_url: null, is_valid: replaceRes.is_valid, validation_results: replaceRes.validation_results, uploaded_at: replaceRes.uploaded_at || new Date().toISOString() } : p)));
                }
                await loadUserPhotos();
              } catch (err) {
                console.error("Replace pose B error:", err);
                toast.error("Failed to retake pose photo. Please try again.");
                await loadUserPhotos();
              } finally {
                setLoading(false);
                setReplacingPhotoId(null);
              }
            } else {
              await uploadPostBPhotos([file]);
              if (!Boolean(sessionStorage.getItem('adminToken'))) {
                setSelfieCooldownSeconds(60);
              }
              setActivePoseBIndex(prev => Math.min(3, prev + 1));
            }
          }
          setShowCamera(false);
          setActiveTaskForCamera(null);
          setReplacingPhotoId(null);
        }}
        stage={activeTaskForCamera ? activeTaskForCamera.stage : (currentStep === 'present' ? 'Present_Neutral' : (isAssignedVariationB ? 'Pose_Variation_B' : 'Pose_Variation_A'))}
        poseNumber={activeTaskForCamera ? activeTaskForCamera.number : (currentStep === 'present' ? (activeSelfieIndex + 1) : (isAssignedVariationB ? (activePoseBIndex + 5) : (activePoseAIndex + 1)))}
        currentCount={
          (activeTaskForCamera?.stage === 'Present_Neutral' || currentStep === 'present') ? validPresentPhotos.length :
          (isAssignedVariationB ? postBPhotos.length : postAPhotos.length)
        }
        maxCount={(activeTaskForCamera?.stage === 'Present_Neutral' || currentStep === 'present') ? 6 : 4}
        title={activeTaskForCamera ? activeTaskForCamera.title : (currentStep === 'present' ? "Present Selfie Verification" : "Pose Verification")}
        description={activeTaskForCamera ? (activeTaskForCamera.caption || activeTaskForCamera.clause) : "Align your face in the oval to capture"}
      />

      {/* Why We Need Photos Modal */}
      {showWhyModal && (
        <div className="lightbox-overlay" onClick={() => setShowWhyModal(false)}>
          <div className="lightbox-content why-modal-card" onClick={e => e.stopPropagation()}>
            <button type="button" className="lightbox-close" onClick={() => setShowWhyModal(false)}>&times;</button>
            <div className="why-modal-body">
              <span className="why-modal-badge">✨ AI Age Progression Project</span>
              <h3 className="why-modal-title">Why do we need these photos?</h3>
              <p className="why-modal-lead">
                Your photos are strictly used to evaluate and train authentic, high-fidelity facial aging and pose progression algorithms.
              </p>
              <ul className="why-modal-list">
                <li>
                  <strong>Historical Photos First (Step 1):</strong> Genuine photos from different life stages allow models to learn authentic human aging trajectories with zero upload delays.
                </li>
                <li>
                  <strong>Live Selfies (Step 2):</strong> 6 front-facing selfies with background variety guarantee identity liveness and multi-lighting calibration.
                </li>
                <li>
                  <strong>Directional & Diagonal Poses (Step 3):</strong> 8 head poses train 3D facial mesh rendering across natural head rotation angles.
                </li>
              </ul>
              <div style={{ marginTop: '1.25rem', textAlign: 'right' }}>
                <button
                  type="button"
                  className="sticky-action-btn primary-btn"
                  style={{ display: 'inline-block', width: 'auto', padding: '0.6rem 1.5rem' }}
                  onClick={() => setShowWhyModal(false)}
                >
                  Understood
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Lightbox Overlay for inspecting images */}
      {selectedImage && (
        <div className="lightbox-overlay" onClick={() => setSelectedImage(null)}>
          <div className="lightbox-content" onClick={e => e.stopPropagation()}>
            <button type="button" className="lightbox-close" onClick={() => setSelectedImage(null)}>&times;</button>
            <img src={selectedImage} alt="Expanded view" />
          </div>
        </div>
      )}

      {/* Professional AI Biometric Processing Modal */}
      <ProcessingModal {...uploadModal} />
    </div>
  );
};

export default PhotoUpload;

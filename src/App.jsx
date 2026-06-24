import React, { useState, useEffect } from 'react';
import { 
  Activity, 
  AlertTriangle, 
  TrendingUp, 
  CheckCircle2, 
  Sliders, 
  Calendar, 
  AlertCircle,
  HelpCircle,
  Wrench,
  Gauge
} from 'lucide-react';
import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
  ReferenceDot,
  Legend
} from 'recharts';
import './App.css';

function App() {
  const [meta, setMeta] = useState(null);
  const [loadingMeta, setLoadingMeta] = useState(true);
  const [loadingDetect, setLoadingDetect] = useState(false);
  const [error, setError] = useState(null);

  // Form selections (transient inside target modal)
  const [selectedFleet, setSelectedFleet] = useState('');
  const [selectedCar, setSelectedCar] = useState('');
  const [selectedDoor, setSelectedDoor] = useState('');
  const [selectedDate, setSelectedDate] = useState('');
  const [alpha, setAlpha] = useState(0.01);
  const [sideRule, setSideRule] = useState('halves');

  // Currently applied target variables for active diagnosis
  const [appliedFleet, setAppliedFleet] = useState('');
  const [appliedCar, setAppliedCar] = useState('');
  const [appliedDoor, setAppliedDoor] = useState('');
  const [appliedDate, setAppliedDate] = useState('');
  const [isModalOpen, setIsModalOpen] = useState(false);

  // Results
  const [result, setResult] = useState(null);
  const [activeLevel, setActiveLevel] = useState('door'); // door, fleet_side, fleet, global_side, global

  // API base url (Assumes FastAPI runs on port 8000)
  const API_BASE = 'http://127.0.0.1:8000';

  // Fetch metadata on mount
  // Helper to run detection with specific params
  const triggerDetectionWithParams = (f, c, d, dateVal, a, side) => {
    setLoadingDetect(true);
    setError(null);

    const payload = {
      fleet_id: parseInt(f),
      car_no: parseInt(c),
      door_no: parseInt(d),
      detect_date: dateVal,
      alpha: parseFloat(a),
      side_rule: side
    };

    fetch(`${API_BASE}/api/detect`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })
      .then(async res => {
        if (!res.ok) {
          const text = await res.text();
          let detail = 'API Server Error';
          try {
            const parsed = JSON.parse(text);
            detail = parsed.detail || detail;
          } catch (e) {
            detail = text || detail;
          }
          throw new Error(detail);
        }
        return res.json();
      })
      .then(data => {
        setResult(data);
        setLoadingDetect(false);
      })
      .catch(err => {
        setError(err.message);
        setResult(null);
        setLoadingDetect(false);
      });
  };

  // Fetch metadata on mount & parse query strings
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const queryFleet = params.get('fleet');
    const queryCar = params.get('car');
    const queryDoor = params.get('door');
    const queryDate = params.get('date');
    const queryAlpha = params.get('alpha');
    const querySide = params.get('side_rule');

    fetch(`${API_BASE}/api/meta`)
      .then(res => {
        if (!res.ok) throw new Error('Failed to load initial metadata.');
        return res.json();
      })
      .then(data => {
        setMeta(data);
        setLoadingMeta(false);

        // Resolve selections
        let fleetVal = queryFleet || '';
        let carVal = queryCar || '';
        let doorVal = queryDoor || '';
        let dateVal = queryDate || data.max_date || '';
        let alphaVal = queryAlpha ? parseFloat(queryAlpha) : 0.01;
        let sideVal = querySide || 'halves';

        if (!queryFleet && data.hierarchy && data.hierarchy.length > 0) {
          const firstFleet = data.hierarchy[0];
          fleetVal = firstFleet.fleet_id.toString();

          if (firstFleet.cars && firstFleet.cars.length > 0) {
            const firstCar = firstFleet.cars[0];
            carVal = firstCar.car_no.toString();

            if (firstCar.doors && firstCar.doors.length > 0) {
              doorVal = firstCar.doors[0].toString();
            }
          }
        } else if (queryFleet) {
          // If query values exist but secondary values are missing, try fallback
          const fleetObj = data.hierarchy.find(h => h.fleet_id.toString() === fleetVal);
          if (fleetObj && fleetObj.cars) {
            if (!carVal && fleetObj.cars.length > 0) {
              carVal = fleetObj.cars[0].car_no.toString();
            }
            const carObj = fleetObj.cars.find(c => c.car_no.toString() === carVal);
            if (carObj && carObj.doors && !doorVal && carObj.doors.length > 0) {
              doorVal = carObj.doors[0].toString();
            }
          }
        }

        setSelectedFleet(fleetVal);
        setSelectedCar(carVal);
        setSelectedDoor(doorVal);
        setSelectedDate(dateVal);

        setAppliedFleet(fleetVal);
        setAppliedCar(carVal);
        setAppliedDoor(doorVal);
        setAppliedDate(dateVal);

        setAlpha(alphaVal);
        setSideRule(sideVal);

        // Auto trigger detection if valid parameters exist
        if (fleetVal && carVal && doorVal && dateVal) {
          triggerDetectionWithParams(fleetVal, carVal, doorVal, dateVal, alphaVal, sideVal);
        }
      })
      .catch(err => {
        setError(err.message);
        setLoadingMeta(false);
      });
  }, []);

  // Update dependent selections when Fleet changes
  const handleFleetChange = (e) => {
    const fleetId = e.target.value;
    setSelectedFleet(fleetId);

    const fleetObj = meta.hierarchy.find(h => h.fleet_id.toString() === fleetId);
    if (fleetObj && fleetObj.cars && fleetObj.cars.length > 0) {
      const carObj = fleetObj.cars[0];
      setSelectedCar(carObj.car_no.toString());
      if (carObj.doors && carObj.doors.length > 0) {
        setSelectedDoor(carObj.doors[0].toString());
      }
    } else {
      setSelectedCar('');
      setSelectedDoor('');
    }
  };

  // Update dependent selections when Car changes
  const handleCarChange = (e) => {
    const carNo = e.target.value;
    setSelectedCar(carNo);

    const fleetObj = meta.hierarchy.find(h => h.fleet_id.toString() === selectedFleet);
    if (fleetObj) {
      const carObj = fleetObj.cars.find(c => c.car_no.toString() === carNo);
      if (carObj && carObj.doors && carObj.doors.length > 0) {
        setSelectedDoor(carObj.doors[0].toString());
      } else {
        setSelectedDoor('');
      }
    }
  };

  const handleAlphaChange = (newAlpha) => {
    setAlpha(newAlpha);
    if (appliedFleet && appliedCar && appliedDoor && appliedDate) {
      triggerDetectionWithParams(appliedFleet, appliedCar, appliedDoor, appliedDate, newAlpha, sideRule);
    }
  };

  const handleModalCancel = () => {
    setSelectedFleet(appliedFleet);
    setSelectedCar(appliedCar);
    setSelectedDoor(appliedDoor);
    setSelectedDate(appliedDate);
    setIsModalOpen(false);
  };

  const handleModalApply = () => {
    setAppliedFleet(selectedFleet);
    setAppliedCar(selectedCar);
    setAppliedDoor(selectedDoor);
    setAppliedDate(selectedDate);
    setIsModalOpen(false);

    triggerDetectionWithParams(selectedFleet, selectedCar, selectedDoor, selectedDate, alpha, sideRule);
  };

  // Chart node click handler to analyze clicked date in a new tab
  const handleChartClick = (state) => {
    if (state && state.activeLabel && /^\d{4}-\d{2}-\d{2}$/.test(state.activeLabel)) {
      const clickedDate = state.activeLabel;
      const url = `${window.location.pathname}?fleet=${appliedFleet}&car=${appliedCar}&door=${appliedDoor}&date=${clickedDate}&alpha=${alpha}&side_rule=${sideRule}`;
      window.open(url, '_blank');
    }
  };

  // Helper to get status class
  const getStatusClass = (status) => {
    if (status === 'SLOW_ANOMALY' || status === 'FAST_ANOMALY' || status === 'ANOMALY') return 'anomaly';
    if (status === 'STATISTICAL_SHIFT' || status === 'UPPER_BASELINE_WATCH') return 'shift';
    return 'normal';
  };

  // Helper to render trend status class
  const getTrendStatusClass = (status) => {
    if (status === 'TREND_ANOMALY') return 'anomaly';
    if (status === 'TREND_WATCH') return 'shift';
    return 'normal';
  };

  // Helper to get descriptive status string
  const getStatusDescription = (status) => {
    switch (status) {
      case 'FAST_ANOMALY':
        return '동작 시간 관리 하한 초과 (과속 경보 / FAST_ANOMALY)';
      case 'SLOW_ANOMALY':
        return '예측치 및 관리 임계 동시 초과 (지연 경보 / SLOW_ANOMALY)';
      case 'UPPER_BASELINE_WATCH':
        return '임계 초과이나 통계 예측 범위 내 (정밀 모니터링 / UPPER_BASELINE_WATCH)';
      case 'STATISTICAL_SHIFT':
        return '통계적 편차 감지이나 임계치 이내 (추세적 주의 / STATISTICAL_SHIFT)';
      case 'NORMAL':
        return '정상 동작 (NORMAL)';
      default:
        return status || '정상 동작';
    }
  };

  // Active level data
  const levelData = result && result.series && result.series[activeLevel];

  // Helper for ComposedChart prediction interval visualization
  const getChartData = () => {
    if (!levelData) return [];
    return levelData.history;
  };

  // Format prediction interval string
  const formatInterval = (alphaVal) => {
    return `${((1 - alphaVal) * 100).toFixed(1)}%`;
  };

  return (
    <div className="app-container">
      {/* Header */}
      <header className="app-header animate-fade-in">
        <div className="logo-section">
          <Activity className="logo-icon" size={32} />
          <div>
            <h1>철도차량 DCU 출입문 이상 상태 진단 시스템</h1>
            <p>시계열 예측 및 누적 열화 트렌드 기반 예방정비 스마트 대시보드</p>
          </div>
        </div>
        <div className="system-status-indicator">
          <span className="pulse-indicator pulse-success"></span>
          <span>진단 분석 엔진 연결 완료 (Python 3.12)</span>
        </div>
      </header>

      {/* Control Panel Bar */}
      <section className="glass-panel control-panel-bar animate-fade-in" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '1.25rem 1.75rem', gap: '1.5rem', flexWrap: 'wrap', marginBottom: '1rem' }}>
        {loadingMeta ? (
          <div style={{ textAlign: 'center', width: '100%', padding: '0.5rem' }}>
            계통 메타데이터 로드 중...
          </div>
        ) : (
          <>
            <div className="target-display-section" style={{ display: 'flex', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
              <div className="target-status-badge" style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', background: 'rgba(59, 130, 246, 0.08)', padding: '0.5rem 1rem', borderRadius: '10px', border: '1px solid rgba(59, 130, 246, 0.15)', fontSize: '0.9rem', color: 'var(--text-main)' }}>
                <span style={{ fontWeight: 'bold', color: 'var(--color-primary)' }}>분석 대상:</span>
                <span>{appliedFleet ? `${appliedFleet}편성` : '-'} {appliedCar ? `${appliedCar}호차` : '-'} {appliedDoor ? `${appliedDoor}번 도어` : '-'}</span>
                <span style={{ color: 'rgba(255, 255, 255, 0.15)', margin: '0 0.25rem' }}>|</span>
                <span style={{ color: 'var(--text-muted)' }}>{appliedDate || '-'}</span>
              </div>
              <button 
                className="change-target-btn" 
                onClick={() => setIsModalOpen(true)}
                style={{ 
                  background: 'rgba(255,255,255,0.03)', 
                  border: '1px solid rgba(255,255,255,0.08)', 
                  color: 'var(--text-main)', 
                  padding: '0.5rem 1rem', 
                  borderRadius: '10px', 
                  cursor: 'pointer', 
                  fontSize: '0.875rem', 
                  fontWeight: '600', 
                  display: 'flex', 
                  alignItems: 'center', 
                  gap: '0.4rem', 
                  transition: 'var(--transition-fast)' 
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,0.08)'; e.currentTarget.style.borderColor = 'rgba(59,130,246,0.3)'; }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,0.03)'; e.currentTarget.style.borderColor = 'rgba(255,255,255,0.08)'; }}
              >
                <Wrench size={14} />
                대상 변경 / 검색
              </button>
            </div>

            <div className="sensitivity-section" style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
              <label style={{ fontSize: '0.8rem', fontWeight: '600', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>분석 민감도:</label>
              <select 
                className="form-select" 
                value={alpha} 
                onChange={e => handleAlphaChange(parseFloat(e.target.value))}
                style={{ width: 'auto', minWidth: '220px', padding: '0.5rem 1rem' }}
              >
                <option value="0.01">낮은 민감도 (유의수준 99% / α=0.01)</option>
                <option value="0.05">보통 민감도 (유의수준 95% / α=0.05)</option>
              </select>
            </div>
          </>
        )}
      </section>

      {/* Main Error Alert */}
      {error && (
        <div className="glass-panel diagnosis-panel alert animate-fade-in" style={{ borderColor: 'var(--color-danger)' }}>
          <div className="diagnosis-title">
            <AlertCircle size={20} />
            <span>오류 발생</span>
          </div>
          <div className="diagnosis-desc">{error}</div>
        </div>
      )}

      {/* Dashboard Result View */}
      {loadingDetect ? (
        <div className="glass-panel loading-container animate-fade-in">
          <div className="spinner"></div>
          <p>시계열 모델 기반 계통 통합 진단 및 누적 열화 트렌드 분석을 실행 중입니다...</p>
        </div>
      ) : result ? (
        <div className="dashboard-grid animate-fade-in">
          
          {/* LEFT SIDEBAR: Summary & Hierarchy */}
          <div className="summary-sidebar">
            
            {/* Final Status Card */}
            <div className={`glass-panel summary-card ${result.summary.inspection_required ? 'anomaly' : result.summary.system_review_required ? 'warning' : 'normal'}`}>
              <div className="summary-header">
                <h2>진단 분석 종합 요약</h2>
                <span className={`status-badge ${getStatusClass(result.summary.point_status)}`}>
                  {result.summary.point_status}
                </span>
              </div>
              
              <div className="score-display" style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', alignItems: 'center' }}>
                <div style={{ display: 'flex', gap: '1.5rem', justifyContent: 'center', width: '100%', margin: '0.5rem 0' }}>
                  <div style={{ textAlign: 'center', flex: 1 }}>
                    <div className="score-value" style={{ fontSize: '2.5rem' }}>{result.summary.S_final != null ? Number(result.summary.S_final).toFixed(3) : '-'}</div>
                    <div className="score-label" style={{ fontSize: '0.7rem' }}>조치 우선순위 지수 (S_final)</div>
                  </div>
                  <div style={{ textAlign: 'center', flex: 1, borderLeft: '1px solid rgba(255,255,255,0.08)' }}>
                    <div className="score-value" style={{ fontSize: '2.5rem', backgroundImage: 'linear-gradient(135deg, #ffffff 40%, #c084fc 100%)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>{result.summary.S_final_statistical != null ? Number(result.summary.S_final_statistical).toFixed(3) : '-'}</div>
                    <div className="score-label" style={{ fontSize: '0.7rem' }}>통계적 오차 지수 (S_stat)</div>
                  </div>
                </div>
              </div>

              {/* Diagnosis Alert Banner */}
              <div className={`diagnosis-panel ${result.summary.inspection_required ? 'alert' : 'info'}`} 
                   style={{ 
                     marginTop: '1rem', 
                     borderColor: result.summary.inspection_required ? 'var(--color-danger)' : result.summary.system_review_required ? 'var(--color-warning)' : 'var(--color-success)',
                     background: result.summary.inspection_required ? 'rgba(239, 68, 68, 0.04)' : result.summary.system_review_required ? 'rgba(245, 158, 11, 0.04)' : 'rgba(16, 185, 129, 0.04)'
                   }}>
                <div className="diagnosis-title" style={{ color: result.summary.inspection_required ? 'var(--color-danger)' : result.summary.system_review_required ? 'var(--color-warning)' : 'var(--color-success)' }}>
                  {result.summary.inspection_required ? <AlertTriangle size={18} /> : result.summary.system_review_required ? <AlertCircle size={18} /> : <CheckCircle2 size={18} />}
                  <span>
                    {result.summary.inspection_required ? '중점 점검 권고' : result.summary.system_review_required ? '계통적 분석 권고' : '정상 동작 상태'}
                  </span>
                </div>
                <div className="diagnosis-desc">
                  종합 상태: <strong>{getStatusDescription(result.summary.door_status)}</strong>
                  <br />
                  <span style={{ fontSize: '0.8rem', display: 'block', marginTop: '0.4rem' }}>
                    {result.summary.inspection_required 
                      ? '※ 해당 출입문 혹은 소속 편성 계통에서 관리 임계치를 벗어나 현장 정밀 진단이 강력히 권장됩니다.' 
                      : result.summary.system_review_required 
                        ? '※ 노선 내 기온, 기압 또는 공통 선로 계통에서 이상 편차가 발견되었습니다. 시스템 환경 인자 분석이 필요합니다.'
                        : '※ 동작 상태 변동성 및 누적 열화 트렌드가 관리 기준 내에 있어 안전한 동작을 보이고 있습니다.'}
                  </span>
                </div>
              </div>

              {/* Detailed Diagnostics Table */}
              <div style={{ marginTop: '1.25rem', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                <span style={{ fontSize: '0.75rem', fontWeight: '600', color: 'var(--text-dark)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>진단 계통별 결과 요약 (당일 vs 누적추세)</span>
                <div style={{ display: 'grid', gridTemplateColumns: '1.1fr 1fr 1.1fr', gap: '0.4rem', background: 'rgba(255,255,255,0.01)', padding: '0.5rem', borderRadius: '8px', border: '1px solid rgba(255,255,255,0.03)', fontSize: '0.75rem' }}>
                  <div style={{ color: 'var(--text-muted)', fontWeight: '600' }}>구분</div>
                  <div style={{ color: 'var(--text-muted)', fontWeight: '600', textAlign: 'center' }}>당일 개별 진단</div>
                  <div style={{ color: 'var(--text-muted)', fontWeight: '600', textAlign: 'center' }}>누적 추세 진단</div>
                  
                  <div>장치 단위</div>
                  <div style={{ textAlign: 'center' }}><span className={`status-badge ${getStatusClass(result.summary.door_status)}`} style={{ fontSize: '0.6rem', padding: '0.15rem 0.35rem' }}>{result.summary.door_status}</span></div>
                  <div style={{ textAlign: 'center' }}><span className={`status-badge ${getTrendStatusClass(result.summary.door_trend_status)}`} style={{ fontSize: '0.6rem', padding: '0.15rem 0.35rem' }}>{result.summary.door_trend_status}</span></div>
                  
                  <div>편성 단위</div>
                  <div style={{ textAlign: 'center' }}><span className={`status-badge ${getStatusClass(result.summary.local_status)}`} style={{ fontSize: '0.6rem', padding: '0.15rem 0.35rem' }}>{result.summary.local_status}</span></div>
                  <div style={{ textAlign: 'center' }}><span className={`status-badge ${getTrendStatusClass(result.summary.local_trend_status)}`} style={{ fontSize: '0.6rem', padding: '0.15rem 0.35rem' }}>{result.summary.local_trend_status}</span></div>
                  
                  <div>노선 단위</div>
                  <div style={{ textAlign: 'center' }}><span className={`status-badge ${getStatusClass(result.summary.system_status)}`} style={{ fontSize: '0.6rem', padding: '0.15rem 0.35rem' }}>{result.summary.system_status}</span></div>
                  <div style={{ textAlign: 'center' }}><span className={`status-badge ${getTrendStatusClass(result.summary.system_trend_status)}`} style={{ fontSize: '0.6rem', padding: '0.15rem 0.35rem' }}>{result.summary.system_trend_status}</span></div>
                </div>
              </div>

              {/* Action Directives */}
              <div style={{ marginTop: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.4rem', background: 'rgba(255,255,255,0.02)', padding: '0.6rem 0.75rem', borderRadius: '8px', border: '1px solid rgba(255,255,255,0.04)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.8rem' }}>
                  <span style={{ color: 'var(--text-muted)' }}>예방 정비 조치성:</span>
                  <span style={{ fontWeight: '700', color: result.summary.inspection_required ? 'var(--color-danger)' : 'var(--color-success)' }}>
                    {result.summary.inspection_required ? '현장 점검 대상' : '모니터링 유지'}
                  </span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.8rem' }}>
                  <span style={{ color: 'var(--text-muted)' }}>계통적 영향 검토:</span>
                  <span style={{ fontWeight: '700', color: result.summary.system_review_required ? 'var(--color-warning)' : 'var(--color-success)' }}>
                    {result.summary.system_review_required ? '인자 분석 필요' : '특이사항 없음'}
                  </span>
                </div>
              </div>

              <div className="meta-info-grid">
                <div className="meta-item">
                  <span className="meta-label">진단 분석 대상</span>
                  <span className="meta-value">{result.summary.fleet_id}편성 {result.summary.car_no}호차 {result.summary.door_no}번 도어</span>
                </div>
                <div className="meta-item">
                  <span className="meta-label">동작 분석 일자</span>
                  <span className="meta-value">{result.summary.detect_date}</span>
                </div>
              </div>
            </div>

            {/* Hierarchy Level Selection */}
            <div className="glass-panel hierarchy-card">
              <h3>진단 정보 레벨 계통망 (Hierarchy Levels)</h3>
              <div className="hierarchy-list">
                {[
                  { id: 'door', label: '장치 단위 (개별 출입문)', desc: `${appliedFleet}편성 ${appliedCar}호차 ${appliedDoor}번 출입문`, weight: '60%' },
                  { id: 'fleet_side', label: '동일 측면 계통 (24개 도어 그룹)', desc: `${appliedFleet}편성 동일 측면 도어 군`, weight: '12.5%' },
                  { id: 'fleet', label: '편성 계통 (열차 48개 도어 전체)', desc: `${appliedFleet}편성 전체 도어 군`, weight: '12.5%' },
                  { id: 'global_side', label: '노선 측면 계통 (전 열차 동일측)', desc: '노선 운행 열차 동일 측면 도어 군', weight: '7.5%' },
                  { id: 'global', label: '노선 통합 계통 (노선 도어 전체)', desc: '노선 운행 열차 전체 도어 군', weight: '7.5%' }
                ].map(lvl => {
                  const metrics = result.series[lvl.id]?.metrics;
                  const pointStatus = metrics?.point_status || 'NORMAL';
                  const trendStatus = metrics?.trend_status || 'NORMAL';
                  const opScore = metrics?.operational_score || 0;
                  
                  return (
                    <div 
                      key={lvl.id} 
                      className={`hierarchy-item ${activeLevel === lvl.id ? 'active' : ''}`}
                      onClick={() => setActiveLevel(lvl.id)}
                    >
                      <div className="hierarchy-name-col">
                        <span className="label">{lvl.label}</span>
                        <span className="desc">{lvl.desc}</span>
                        <span style={{ fontSize: '0.7rem', color: 'var(--text-dark)' }}>가중치 {lvl.weight}</span>
                      </div>
                      <div className="hierarchy-status-col" style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem', alignItems: 'flex-end' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '0.25rem' }}>
                          <span style={{ fontSize: '0.55rem', color: 'var(--text-dark)' }}>ARIMA</span>
                          <span className={`status-badge ${getStatusClass(pointStatus)}`} style={{fontSize: '0.6rem', padding: '0.15rem 0.3rem', minWidth: '45px', textAlign: 'center'}}>
                            {pointStatus === 'STATISTICAL_SHIFT' ? 'SHIFT' : pointStatus}
                          </span>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '0.25rem' }}>
                          <span style={{ fontSize: '0.55rem', color: 'var(--text-dark)' }}>EWMA</span>
                          <span className={`status-badge ${getTrendStatusClass(trendStatus)}`} style={{fontSize: '0.6rem', padding: '0.15rem 0.3rem', minWidth: '45px', textAlign: 'center'}}>
                            {trendStatus === 'TREND_ANOMALY' ? 'ANOMALY' : trendStatus === 'TREND_WATCH' ? 'WATCH' : 'NORMAL'}
                          </span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* RIGHT PANELS: Charts and Detail Metrics */}
          <div className="analytics-content">
            
            {/* Top Stats of Selected Level */}
            {levelData && (
              <div className="glass-panel" style={{ padding: '1.5rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
                  <h3 style={{ fontSize: '1.25rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <Gauge size={20} />
                    <span>진단 계통 수준별 심층 지표 분석</span>
                  </h3>
                  <span className="level-badge">{activeLevel === 'door' ? '장치 레벨' : activeLevel === 'fleet_side' ? '편성 측면' : activeLevel === 'fleet' ? '편성 전체' : activeLevel === 'global_side' ? '노선 측면' : '노선 통합'}</span>
                </div>
                
                <div className="metrics-groups-container" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '1.25rem', marginTop: '0.75rem' }}>
                  
                  {/* Group 1: 시간 및 예측치 */}
                  <div className="metrics-group-box" style={{ background: 'rgba(255, 255, 255, 0.01)', border: '1px solid rgba(255, 255, 255, 0.04)', borderRadius: '12px', padding: '1.25rem', display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
                    <div style={{ fontSize: '0.75rem', fontWeight: '700', color: 'var(--color-primary)', textTransform: 'uppercase', letterSpacing: '0.05em', borderBottom: '1px solid rgba(255, 255, 255, 0.05)', paddingBottom: '0.5rem', marginBottom: '0.25rem' }}>
                      모델 예측 및 시간 데이터
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '0.75rem' }}>
                      <div className="metric-widget-sub" style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                        <span style={{ fontSize: '0.7rem', color: 'var(--text-dark)' }}>실제 개방 시간</span>
                        <span style={{ fontSize: '1.25rem', fontWeight: '700', fontFamily: 'var(--font-title)', color: 'var(--text-main)' }}>{levelData.metrics.actual != null ? Number(levelData.metrics.actual).toFixed(3) : '-'}초</span>
                      </div>
                      <div className="metric-widget-sub" style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                        <span style={{ fontSize: '0.7rem', color: 'var(--text-dark)' }}>모델 예측 시간</span>
                        <span style={{ fontSize: '1.25rem', fontWeight: '700', fontFamily: 'var(--font-title)', color: 'var(--text-main)' }}>{levelData.metrics.forecast != null ? Number(levelData.metrics.forecast).toFixed(3) : '-'}초</span>
                      </div>
                      <div className="metric-widget-sub" style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                        <span style={{ fontSize: '0.7rem', color: 'var(--text-dark)' }}>통계적 예측 상한</span>
                        <span style={{ fontSize: '1.25rem', fontWeight: '700', fontFamily: 'var(--font-title)', color: 'var(--text-muted)' }}>{levelData.metrics.upper_ci != null ? Number(levelData.metrics.upper_ci).toFixed(3) : '-'}초</span>
                      </div>
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: 'rgba(255, 255, 255, 0.02)', padding: '0.6rem 0.85rem', borderRadius: '8px', border: '1px solid rgba(255, 255, 255, 0.03)', fontSize: '0.8rem', marginTop: 'auto' }}>
                      <span style={{ color: 'var(--text-muted)' }}>ARIMA 상한 초과</span>
                      <span className={`status-badge ${levelData.metrics.arima_upper_exceed ? 'anomaly' : 'normal'}`} style={{ fontSize: '0.65rem', padding: '0.15rem 0.45rem' }}>
                        {levelData.metrics.arima_upper_exceed ? 'EXCEED' : 'SAFE'}
                      </span>
                    </div>
                  </div>

                  {/* Group 2: 엔지니어링 가드레일 (절대 한계치) */}
                  <div className="metrics-group-box" style={{ background: 'rgba(255, 255, 255, 0.01)', border: '1px solid rgba(255, 255, 255, 0.04)', borderRadius: '12px', padding: '1.25rem', display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
                    <div style={{ fontSize: '0.75rem', fontWeight: '700', color: '#a855f7', textTransform: 'uppercase', letterSpacing: '0.05em', borderBottom: '1px solid rgba(255, 255, 255, 0.05)', paddingBottom: '0.5rem', marginBottom: '0.25rem' }}>
                      엔지니어링 절대 가드레일
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                      <div className="metric-widget-sub" style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                        <span style={{ fontSize: '0.7rem', color: 'var(--text-dark)' }}>절대 상한 (느림)</span>
                        <span style={{ fontSize: '1.35rem', fontWeight: '700', fontFamily: 'var(--font-title)', color: '#a855f7' }}>{levelData.metrics.absolute_upper_limit != null ? Number(levelData.metrics.absolute_upper_limit).toFixed(3) : '-'}초</span>
                        <span className={`status-badge ${levelData.metrics.absolute_upper_exceed ? 'anomaly' : 'normal'}`} style={{ fontSize: '0.6rem', padding: '0.15rem 0.35rem', alignSelf: 'flex-start', marginTop: '0.25rem', minWidth: '60px', textAlign: 'center' }}>
                          {levelData.metrics.absolute_upper_exceed ? 'EXCEED' : 'SAFE'}
                        </span>
                      </div>
                      <div className="metric-widget-sub" style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                        <span style={{ fontSize: '0.7rem', color: 'var(--text-dark)' }}>절대 하한 (빠름)</span>
                        <span style={{ fontSize: '1.35rem', fontWeight: '700', fontFamily: 'var(--font-title)', color: '#14b8a6' }}>{levelData.metrics.absolute_lower_limit != null ? Number(levelData.metrics.absolute_lower_limit).toFixed(3) : '-'}초</span>
                        <span className={`status-badge ${levelData.metrics.absolute_lower_exceed ? 'anomaly' : 'normal'}`} style={{ fontSize: '0.6rem', padding: '0.15rem 0.35rem', alignSelf: 'flex-start', marginTop: '0.25rem', minWidth: '60px', textAlign: 'center' }}>
                          {levelData.metrics.absolute_lower_exceed ? 'EXCEED' : 'SAFE'}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Group 3: 종합 진단 & 상태 판정 */}
                  <div className="metrics-group-box" style={{ background: 'rgba(255, 255, 255, 0.01)', border: '1px solid rgba(255, 255, 255, 0.04)', borderRadius: '12px', padding: '1.25rem', display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
                    <div style={{ fontSize: '0.75rem', fontWeight: '700', color: 'var(--color-warning)', textTransform: 'uppercase', letterSpacing: '0.05em', borderBottom: '1px solid rgba(255, 255, 255, 0.05)', paddingBottom: '0.5rem', marginBottom: '0.25rem' }}>
                      이상 분석 및 조치 지시
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem', justifyContent: 'center', height: '100%' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.8rem' }}>
                        <span style={{ color: 'var(--text-muted)' }}>ARIMA 상태</span>
                        <span className={`status-badge ${getStatusClass(levelData.metrics.point_status)}`} style={{ fontSize: '0.65rem', padding: '0.15rem 0.45rem', minWidth: '85px', textAlign: 'center' }}>
                          {levelData.metrics.point_status}
                        </span>
                      </div>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.8rem' }}>
                        <span style={{ color: 'var(--text-muted)' }}>EWMA 트렌드</span>
                        <span className={`status-badge ${getTrendStatusClass(levelData.metrics.trend_status)}`} style={{ fontSize: '0.65rem', padding: '0.15rem 0.45rem', minWidth: '85px', textAlign: 'center' }}>
                          {levelData.metrics.trend_status}
                        </span>
                      </div>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.8rem', borderTop: '1px solid rgba(255, 255, 255, 0.05)', paddingTop: '0.6rem', marginTop: '0.25rem' }}>
                        <span style={{ color: 'var(--text-main)', fontWeight: '600' }}>현장 점검 필요</span>
                        <span className={`status-badge ${levelData.metrics.inspection_required ? 'anomaly' : 'normal'}`} style={{ fontSize: '0.65rem', padding: '0.2rem 0.5rem', fontWeight: 'bold' }}>
                          {levelData.metrics.inspection_required ? '점검 대상' : '불필요'}
                        </span>
                      </div>
                    </div>
                  </div>

                </div>
              </div>
            )}

            {/* Chart 1: ARIMA Forecast & Prediction Interval */}
            <div className="glass-panel chart-card">
              <div className="chart-header">
                <h3>
                  <Activity size={18} style={{ marginRight: 6, color: 'var(--color-primary)' }} />
                  출입문 개방 동작 시간 시계열 트렌드 및 통계적 예측 한계선 ({formatInterval(alpha)} PI)
                </h3>
              </div>
              
              <div className="chart-container">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart 
                    data={getChartData()} 
                    margin={{ top: 15, right: 30, left: 30, bottom: 5 }}
                    onClick={handleChartClick}
                    style={{ cursor: 'pointer' }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                    <XAxis dataKey="date" stroke="var(--text-dark)" fontSize={11} />
                    <YAxis 
                      stroke="var(--text-dark)" 
                      fontSize={11} 
                      width={65}
                      tickFormatter={(value) => Number(value).toFixed(3)}
                      domain={['dataMin - 0.05', 'dataMax + 0.05']}
                    />
                    <Tooltip 
                      contentStyle={{ backgroundColor: 'var(--bg-surface-elevated)', borderColor: 'var(--border-glass)' }} 
                      formatter={(value) => typeof value === 'number' ? [value.toFixed(3), '동작 시간'] : [value, '동작 시간']}
                    />
                    <Legend />
                    <Line 
                      type="monotone" 
                      dataKey="actual" 
                      name="실제 개방 동작 시간 (초)" 
                      stroke="#3b82f6" 
                      strokeWidth={2}
                      dot={false}
                      activeDot={{ r: 6 }} 
                    />
                    <Line 
                      type="monotone" 
                      dataKey="upper_ci" 
                      name="일별 예측 상한선 (통계)" 
                      stroke="#db2777" 
                      strokeWidth={1.5}
                      strokeDasharray="4 4"
                      connectNulls={true}
                      dot={false}
                    />
                    <Line 
                      type="monotone" 
                      dataKey="forecast" 
                      name="통계 예측 모델 추세" 
                      stroke="#f59e0b" 
                      strokeWidth={1}
                      strokeDasharray="3 3"
                      connectNulls={true}
                      dot={false}
                    />
                    {/* Highlight target day forecast and actual */}
                    {levelData && (
                      <ReferenceDot
                        x={result.summary.detect_date}
                        y={levelData.metrics.forecast}
                        r={6}
                        fill="#f59e0b"
                        stroke="#070a13"
                        strokeWidth={2}
                        name="통계적 예측치"
                      />
                    )}
                    {levelData && (
                      <ReferenceDot
                        x={result.summary.detect_date}
                        y={levelData.metrics.actual}
                        r={6}
                        fill={
                          levelData.metrics.point_status === 'SLOW_ANOMALY' || levelData.metrics.point_status === 'FAST_ANOMALY'
                            ? '#ef4444'
                            : levelData.metrics.point_status === 'UPPER_BASELINE_WATCH' || levelData.metrics.point_status === 'STATISTICAL_SHIFT'
                            ? '#f59e0b'
                            : '#10b981'
                        }
                        stroke="#070a13"
                        strokeWidth={2}
                        name="선택 일자 실제치"
                      />
                    )}
                    {/* Render Reference Lines with Overlap Resolution */}
                    {(() => {
                      if (!levelData) return null;
                      const upperCi = levelData.metrics.upper_ci;
                      const absUpper = levelData.metrics.absolute_upper_limit;
                      
                      if (upperCi == null || absUpper == null) return null;
                      
                      // Check if prediction upper limit and absolute upper limit overlap
                      const isOverlapping = Math.abs(upperCi - absUpper) < 0.015;
                      
                      if (isOverlapping) {
                        return (
                          <ReferenceLine 
                            y={absUpper} 
                            stroke="var(--color-danger)" 
                            strokeWidth={2}
                            strokeDasharray="4 4" 
                            label={{ 
                              value: `지연 관리 상한 (${Number(absUpper).toFixed(3)}s) & 예측 상한 (통계: ${Number(upperCi).toFixed(3)}s)`, 
                              fill: 'var(--color-danger)', 
                              position: 'top', 
                              fontSize: 10,
                              fontWeight: 'bold'
                            }}
                          />
                        );
                      } else {
                        return (
                          <>
                            <ReferenceLine 
                              y={absUpper} 
                              stroke="var(--color-danger)" 
                              strokeWidth={2}
                              label={{ 
                                value: `지연 관리 상한 (임계: ${Number(absUpper).toFixed(3)}s)`, 
                                fill: 'var(--color-danger)', 
                                position: 'insideBottomLeft', 
                                fontSize: 10,
                                fontWeight: 'bold'
                              }}
                            />
                            <ReferenceLine 
                              y={upperCi} 
                              stroke="#f97316" 
                              strokeWidth={1.5}
                              strokeDasharray="4 4" 
                              label={{ 
                                value: `예측 상한 (통계: ${Number(upperCi).toFixed(3)}s)`, 
                                fill: '#f97316', 
                                position: 'insideTopRight', 
                                fontSize: 10 
                              }}
                            />
                          </>
                        );
                      }
                    })()}
                    {levelData && levelData.metrics.absolute_lower_limit != null && (
                      <ReferenceLine 
                        y={levelData.metrics.absolute_lower_limit} 
                        stroke="#14b8a6" 
                        strokeDasharray="3 3" 
                        strokeWidth={1.5}
                        label={{ value: `과속 관리 하한 (임계: ${Number(levelData.metrics.absolute_lower_limit).toFixed(3)}s)`, fill: '#14b8a6', position: 'insideTopLeft', fontSize: 10 }}
                      />
                    )}
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Chart 2: EWMA Residual Trend */}
            <div className="glass-panel chart-card">
              <div className="chart-header">
                <h3>
                  <TrendingUp size={18} style={{ marginRight: 6, color: 'var(--color-info)' }} />
                  시계열 누적 편차(EWMA) 기반 장치 점진적 열화 추세
                </h3>
              </div>
              
              <div className="chart-container">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart 
                    data={getChartData()} 
                    margin={{ top: 15, right: 30, left: 30, bottom: 5 }}
                    onClick={handleChartClick}
                    style={{ cursor: 'pointer' }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                    <XAxis dataKey="date" stroke="var(--text-dark)" fontSize={11} />
                    <YAxis 
                      stroke="var(--text-dark)" 
                      fontSize={11} 
                      width={65}
                      tickFormatter={(value) => Number(value).toFixed(3)}
                    />
                    <Tooltip 
                      contentStyle={{ backgroundColor: 'var(--bg-surface-elevated)', borderColor: 'var(--border-glass)' }} 
                      formatter={(value) => typeof value === 'number' ? [value.toFixed(3), '누적 표준편차 지표'] : [value, '누적 표준편차 지표']}
                    />
                    <Legend />
                    <Line 
                      type="monotone" 
                      dataKey="residual_z" 
                      name="일별 예측 오차 표준지표" 
                      stroke="#6b7280" 
                      strokeWidth={1}
                      strokeDasharray="2 2"
                      dot={false}
                    />
                    <Line 
                      type="monotone" 
                      dataKey="ewma_z" 
                      name="점진 열화 추세선 (EWMA)" 
                      stroke="#06b6d4" 
                      strokeWidth={2}
                      dot={false}
                    />
                    {levelData && levelData.metrics.ewma_z && (
                      <ReferenceDot
                        x={result.summary.detect_date}
                        y={levelData.metrics.ewma_z}
                        r={6}
                        fill={levelData.metrics.trend_status === 'TREND_ANOMALY' ? '#ef4444' : '#06b6d4'}
                        stroke="#070a13"
                        strokeWidth={2}
                      />
                    )}
                    {/* Watch Limit */}
                    {levelData && levelData.metrics.ewma_watch_limit != null && (
                      <ReferenceLine 
                        y={levelData.metrics.ewma_watch_limit} 
                        stroke="var(--color-warning)" 
                        strokeDasharray="3 3" 
                        label={{ value: `주의 한계선 (주의: ${Number(levelData.metrics.ewma_watch_limit).toFixed(3)})`, fill: 'var(--color-warning)', position: 'insideBottomRight', fontSize: 10 }}
                      />
                    )}
                    {/* Anomaly Limit */}
                    {levelData && levelData.metrics.ewma_anomaly_limit != null && (
                      <ReferenceLine 
                        y={levelData.metrics.ewma_anomaly_limit} 
                        stroke="var(--color-danger)" 
                        strokeDasharray="3 3" 
                        label={{ value: `이상 한계선 (경고: ${Number(levelData.metrics.ewma_anomaly_limit).toFixed(3)})`, fill: 'var(--color-danger)', position: 'insideTopRight', fontSize: 10 }}
                      />
                    )}
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.5rem', display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
                <span>• <strong>점진 열화 추세선 (EWMA)</strong>이 임계치 위에 지속적으로 머무르면 전기식 코일 열화 등 부품의 피로 누적 및 이상을 의미합니다.</span>
                <span>• 최근 3일 동작 주기 중 2일 이상 주의 한계 초과 시 <strong>TREND_WATCH (추세주의)</strong> 경보가 발령됩니다.</span>
              </div>
            </div>

          </div>
        </div>
      ) : (
        <div className="glass-panel empty-state animate-fade-in">
          <HelpCircle size={48} className="empty-icon" />
          <h2>DCU 출입문 동작 분석 및 이상 진단 스마트 대시보드</h2>
          <p>상단의 [대상 변경 / 검색] 버튼을 클릭하고 분석하고자 하는 열차 및 일자를 선택해주세요.</p>
        </div>
      )}

      {/* Target Selection Modal */}
      {isModalOpen && meta && (
        <div className="modal-overlay">
          <div className="glass-panel modal-content animate-fade-in">
            <div className="modal-header">
              <h2>진단 분석 대상 검색 및 설정</h2>
              <button className="close-btn" onClick={handleModalCancel}>&times;</button>
            </div>
            <div className="modal-body">
              <div className="form-group" style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
                <label style={{ fontSize: '0.75rem', fontWeight: '600', color: 'var(--text-muted)' }}><Sliders size={12} style={{marginRight: 4}}/> 열차 편성 (Fleet)</label>
                <select className="form-select" value={selectedFleet} onChange={handleFleetChange}>
                  {meta.hierarchy.map(h => (
                    <option key={h.fleet_id} value={h.fleet_id}>{h.fleet_id}편성</option>
                  ))}
                </select>
              </div>

              <div className="form-group" style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
                <label style={{ fontSize: '0.75rem', fontWeight: '600', color: 'var(--text-muted)' }}><Sliders size={12} style={{marginRight: 4}}/> 차량 호차 (Car)</label>
                <select className="form-select" value={selectedCar} onChange={handleCarChange}>
                  {meta.hierarchy.find(h => h.fleet_id.toString() === selectedFleet)?.cars.map(c => (
                    <option key={c.car_no} value={c.car_no}>{c.car_no}호차</option>
                  )) || []}
                </select>
              </div>

              <div className="form-group" style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
                <label style={{ fontSize: '0.75rem', fontWeight: '600', color: 'var(--text-muted)' }}><Sliders size={12} style={{marginRight: 4}}/> DCU 도어 번호</label>
                <select className="form-select" value={selectedDoor} onChange={e => setSelectedDoor(e.target.value)}>
                  {meta.hierarchy.find(h => h.fleet_id.toString() === selectedFleet)
                    ?.cars.find(c => c.car_no.toString() === selectedCar)?.doors.map(d => (
                      <option key={d} value={d}>{d}번 도어</option>
                    )) || []}
                </select>
              </div>

              <div className="form-group" style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
                <label style={{ fontSize: '0.75rem', fontWeight: '600', color: 'var(--text-muted)' }}><Calendar size={12} style={{marginRight: 4}}/> 진단 분석 일자</label>
                <select className="form-select" value={selectedDate} onChange={e => setSelectedDate(e.target.value)}>
                  {meta.dates.map(d => (
                    <option key={d} value={d}>{d}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="modal-footer">
              <button className="cancel-btn" onClick={handleModalCancel}>취소</button>
              <button className="apply-btn" onClick={handleModalApply}>검색 및 분석 적용</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;

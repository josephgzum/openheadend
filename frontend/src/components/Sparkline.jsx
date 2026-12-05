import React from 'react';

export default function Sparkline({
  values = [],
  width = 88,
  height = 24,
  stroke = '#10b981',
  minFixed = null,
  maxFixed = null,
}) {
  const clean = (values || []).map((v) => (Number.isFinite(Number(v)) ? Number(v) : 0));
  if (clean.length < 2) {
    return (
      <svg width={width} height={height} className="overflow-visible opacity-40">
        <line
          x1={0}
          y1={height / 2}
          x2={width}
          y2={height / 2}
          stroke="#475569"
          strokeWidth="1.2"
          strokeDasharray="2 2"
        />
      </svg>
    );
  }

  const minVal = minFixed !== null ? minFixed : Math.min(...clean);
  const maxVal = maxFixed !== null ? maxFixed : Math.max(...clean);
  const span = maxVal - minVal || 1;
  const pad = 2;
  const innerH = height - pad * 2;
  const stepX = width / (clean.length - 1);

  const coords = clean.map((v, idx) => {
    const x = idx * stepX;
    const norm = Math.max(0, Math.min(1, (v - minVal) / span));
    const y = pad + innerH * (1 - norm);
    return [x, y];
  });

  const linePath = coords
    .map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`)
    .join(' ');
  const areaPath = `${linePath} L${width},${height} L0,${height} Z`;

  return (
    <svg width={width} height={height} className="overflow-visible">
      <path d={areaPath} fill={stroke} fillOpacity="0.14" />
      <path
        d={linePath}
        fill="none"
        stroke={stroke}
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

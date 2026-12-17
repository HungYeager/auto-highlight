import React, { useState, useRef, useLayoutEffect } from 'react';

/**
 * VirtualList: renders only visible rows (+ overscan) regardless of total count.
 * When containerHeight is omitted, fills 100% of its flex/grid parent and tracks
 * exact viewport height via ResizeObserver so dynamic sibling banners/buttons never clip items.
 */
export const VirtualList = ({
  items,
  itemHeight,
  containerHeight,
  bottomPadding = 8,
  renderItem,
  className = '',
  style = {},
}) => {
  const containerRef = useRef(null);
  const [scrollTop, setScrollTop] = useState(0);
  const [measuredHeight, setMeasuredHeight] = useState(() =>
    typeof containerHeight === 'number' ? containerHeight : 400
  );

  useLayoutEffect(() => {
    if (typeof containerHeight === 'number') {
      setMeasuredHeight(containerHeight);
      return undefined;
    }
    const el = containerRef.current;
    if (!el) return undefined;

    const updateHeight = () => {
      if (el.clientHeight > 0) {
        setMeasuredHeight(el.clientHeight);
      }
    };
    updateHeight();

    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(updateHeight);
      ro.observe(el);
      return () => ro.disconnect();
    }
    window.addEventListener('resize', updateHeight);
    return () => window.removeEventListener('resize', updateHeight);
  }, [containerHeight]);

  const hasFixedHeight = typeof containerHeight === 'number';
  const viewportHeight = hasFixedHeight ? containerHeight : measuredHeight;
  const overscan = 6;
  const totalHeight = items.length * itemHeight + (items.length > 0 ? bottomPadding : 0);
  // Clamp scrollTop when items shrink (e.g. switching from a 366-clip batch to a small batch)
  const effectiveScrollTop = Math.min(scrollTop, Math.max(0, totalHeight - viewportHeight));
  const firstVisible = Math.max(0, Math.floor(effectiveScrollTop / itemHeight) - overscan);
  const lastVisible = Math.min(
    items.length,
    Math.ceil((effectiveScrollTop + viewportHeight) / itemHeight) + overscan
  );
  const visible = items.slice(firstVisible, lastVisible);

  return (
    <div
      ref={containerRef}
      style={{ height: hasFixedHeight ? containerHeight : '100%', overflowY: 'auto', ...style }}
      className={className}
      onScroll={e => setScrollTop(e.currentTarget.scrollTop)}
    >
      <div style={{ height: totalHeight, position: 'relative' }}>
        {visible.map((item, i) => {
          const itemIndex = firstVisible + i;
          return (
            <div
              key={itemIndex}
              style={{
                position: 'absolute',
                top: itemIndex * itemHeight,
                left: 0,
                right: 0,
                height: itemHeight,
              }}
            >
              {renderItem(item, itemIndex)}
            </div>
          );
        })}
      </div>
    </div>
  );
};
export default VirtualList;

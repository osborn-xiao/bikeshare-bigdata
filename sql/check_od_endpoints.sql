-- P1-5 验证：od_flow 的 from_station / to_station 是否都在 station_info 中
-- 用于 /api/od/top 接口端点坐标关联检查

USE bikesched;

SELECT 'od_flow_rows' AS item, COUNT(*) AS value FROM od_flow
UNION ALL
SELECT 'missing_from', COUNT(*) FROM od_flow o LEFT JOIN station_info s ON o.from_station = s.station_id WHERE s.station_id IS NULL
UNION ALL
SELECT 'missing_to', COUNT(*) FROM od_flow o LEFT JOIN station_info s ON o.to_station = s.station_id WHERE s.station_id IS NULL
UNION ALL
SELECT 'station_info_rows', COUNT(*) FROM station_info;

-- 列出缺失的端点样本（如果有）
SELECT o.from_station, o.to_station, o.trip_count
FROM od_flow o
LEFT JOIN station_info sf ON o.from_station = sf.station_id
LEFT JOIN station_info st ON o.to_station = st.station_id
WHERE sf.station_id IS NULL OR st.station_id IS NULL
ORDER BY o.trip_count DESC
LIMIT 10;

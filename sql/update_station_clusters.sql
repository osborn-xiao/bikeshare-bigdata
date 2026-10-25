-- Run only AFTER importing the verified member-2 cluster_result CSV.
-- Update cluster fields only, preserving coordinates, names and trip totals.
USE bikesched;
UPDATE station_info AS s
JOIN cluster_result AS c ON c.station_id = s.station_id
SET s.cluster_id = c.cluster_id,
    s.cluster_label = c.cluster_label;

SELECT COUNT(*) AS cluster_rows FROM cluster_result;
SELECT COUNT(*) AS matching_station_clusters
FROM station_info AS s
JOIN cluster_result AS c ON c.station_id = s.station_id
WHERE s.cluster_id = c.cluster_id AND s.cluster_label = c.cluster_label;

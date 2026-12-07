-- GET /network/daily
SELECT service_day, SUM(parcels) AS parcels
FROM synced.fact_parcels_daily
GROUP BY service_day
ORDER BY service_day DESC
LIMIT 30;

-- POST /routes/:route/days/:day/review
UPDATE synced.fact_parcels_daily SET reviewed_by = $1 WHERE route_code = $2 AND service_day = $3;

-- GET /routes/by-name?name=...
SELECT f.service_day, f.parcels
FROM synced.fact_parcels_daily f
JOIN synced.dim_route d ON d.route_name = $1 AND d.route_code = f.route_code;

-- POST /parcels/:id/claim
SELECT status FROM app.claim WHERE parcel_id = $1 FOR UPDATE;
SELECT nextval('routing.claim_seq');
INSERT INTO app.claim (parcel_id, status, claim_number, claimed_by)
VALUES ($1, 'claimed', $2, $3)
ON CONFLICT (parcel_id) DO UPDATE SET status = 'claimed', claim_number = EXCLUDED.claim_number;

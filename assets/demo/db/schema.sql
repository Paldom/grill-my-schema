-- Depot operations app: serving schema
-- synced.*  : replicated nightly from the lakehouse gold layer (pipeline-owned)
-- app.*     : written by this application
-- routing.* : owned by the routing team's service

CREATE TABLE synced.dim_route (
  route_code   varchar(12)  NOT NULL,
  route_name   varchar(80)  NOT NULL,           -- shown in the UI
  depot_code   varchar(8)   NOT NULL,
  retired_on   date         DEFAULT '1900-01-01',
  PRIMARY KEY (route_code)
);

-- one row per depot x route x service day; depot_code = 'ALL' rows hold the network total
-- route_day_key = md5(depot_code || route_code || service_day || day_rank)
CREATE TABLE synced.fact_parcels_daily (
  route_day_key   varchar(32)  NOT NULL,
  depot_code      varchar(8)   NOT NULL,
  route_code      varchar(12)  NOT NULL,
  service_day     date         NOT NULL,
  day_rank        int          NOT NULL,        -- 1 = latest service day
  parcels         bigint       NOT NULL,
  target_parcels  bigint,
  on_time_pct     double precision,
  reviewed_by     varchar(80),
  PRIMARY KEY (route_day_key)
);

CREATE TABLE app.claim (
  parcel_id     varchar(24) PRIMARY KEY,
  status        varchar(12) NOT NULL CHECK (status IN ('claimed', 'released')),
  claim_number  bigint UNIQUE,
  claimed_by    varchar(80) NOT NULL,
  claimed_at    timestamptz NOT NULL DEFAULT now()
);

GRANT ALL ON ALL TABLES IN SCHEMA routing TO depot_app;

CREATE VIEW app.v_network_on_time AS
SELECT service_day, AVG(on_time_pct) AS network_on_time_pct
FROM synced.fact_parcels_daily
GROUP BY service_day;

CREATE VIEW app.v_route_variance AS
SELECT f.service_day, d.route_name, f.parcels - COALESCE(f.target_parcels, 0) AS variance
FROM synced.fact_parcels_daily f
JOIN synced.dim_route d ON d.route_code = f.route_code;

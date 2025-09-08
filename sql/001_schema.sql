-- MariaDB 10.6+ recommended, UTF8MB4, InnoDB
CREATE DATABASE IF NOT EXISTS kpop_tourism
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_general_ci;

USE kpop_tourism;

CREATE TABLE IF NOT EXISTS poi (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  source VARCHAR(32) NOT NULL,
  ext_id VARCHAR(128) NOT NULL,
  name VARCHAR(200) NOT NULL,
  category VARCHAR(80) NOT NULL,
  lat DECIMAL(9,6) NOT NULL,
  lon DECIMAL(9,6) NOT NULL,
  district VARCHAR(120) NULL,
  has_intl_card TINYINT(1) DEFAULT 0,
  has_multilang_menu TINYINT(1) DEFAULT 0,
  good_price_flag TINYINT(1) DEFAULT 0,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uniq_source_ext (source, ext_id),
  KEY idx_category (category),
  KEY idx_district (district),
  KEY idx_lat_lon (lat, lon)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS reviews (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  poi_id BIGINT NOT NULL,
  raw_id VARCHAR(128) NOT NULL,
  lang VARCHAR(8) NULL,
  rating DECIMAL(2,1) NULL,
  text TEXT NULL,
  review_date DATE NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uniq_poi_raw (poi_id, raw_id),
  KEY idx_poi_date (poi_id, review_date),
  FULLTEXT KEY ft_text (text),
  CONSTRAINT fk_reviews_poi FOREIGN KEY (poi_id) REFERENCES poi(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS prices (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  poi_id BIGINT NOT NULL,
  item VARCHAR(120) NOT NULL,
  currency VARCHAR(3) NOT NULL DEFAULT 'KRW',
  price INT NOT NULL,
  snap_date DATE NOT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uniq_price (poi_id, item, snap_date),
  KEY idx_poi_date (poi_id, snap_date),
  CONSTRAINT fk_prices_poi FOREIGN KEY (poi_id) REFERENCES poi(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS events (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  venue VARCHAR(200) NOT NULL,
  venue_poi_id BIGINT NULL,
  artist VARCHAR(160) NULL,
  genre VARCHAR(60) NULL,
  event_date DATE NOT NULL,
  seats INT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  KEY idx_event_date (event_date),
  CONSTRAINT fk_events_poi FOREIGN KEY (venue_poi_id) REFERENCES poi(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS signals (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  area_code VARCHAR(32) NOT NULL,
  signal_date DATE NOT NULL,
  spend_index DECIMAL(7,2) NULL,
  mobility_index DECIMAL(7,2) NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uniq_area_date (area_code, signal_date),
  KEY idx_signal_date (signal_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
-- Fitness data is isolated by prefix. Never modifies existing billiards tables.
CREATE TABLE public.fitness_users (
 id text PRIMARY KEY,
 name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 16),
 username text UNIQUE NOT NULL CHECK (username ~ '^[a-z0-9_]{3,32}$'),
 password_hash text NOT NULL,
 recovery_hash text NOT NULL,
 avatar text NOT NULL DEFAULT '',
 theme text NOT NULL DEFAULT 'light' CHECK(theme IN ('light','dark')),
 language text NOT NULL DEFAULT 'zh' CHECK(language IN ('zh','en')),
 role text NOT NULL DEFAULT 'user' CHECK(role IN ('user','admin')),
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','disabled')),
 created_at bigint NOT NULL
);
CREATE TABLE public.fitness_sessions (
 token_hash text PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.fitness_users(id),
 created bigint NOT NULL, expires bigint NOT NULL, client text NOT NULL
);
CREATE INDEX fitness_sessions_owner ON public.fitness_sessions(user_id);
CREATE INDEX fitness_sessions_expiry ON public.fitness_sessions(expires);
CREATE TABLE public.fitness_photos (
 id text PRIMARY KEY, user_id text NOT NULL REFERENCES public.fitness_users(id),
 mime text NOT NULL CHECK(mime IN ('image/jpeg','image/png')),
 storage_key text NOT NULL UNIQUE, size integer NOT NULL CHECK(size BETWEEN 1 AND 5242880),
 created bigint NOT NULL
);
CREATE TABLE public.fitness_posts (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.fitness_users(id),
 kind text NOT NULL CHECK(kind IN ('力量训练','跑步','骑行','瑜伽','其他运动')),
 minutes integer NOT NULL CHECK(minutes BETWEEN 1 AND 600),
 note text NOT NULL DEFAULT '' CHECK(char_length(note)<=300),
 photo text NOT NULL REFERENCES public.fitness_photos(id),
 created timestamptz NOT NULL DEFAULT now(), day date NOT NULL,
 UNIQUE(user_id,day)
);
CREATE INDEX fitness_posts_day ON public.fitness_posts(day,id DESC);
CREATE TABLE public.fitness_likes (
 post_id bigint NOT NULL REFERENCES public.fitness_posts(id),
 user_id text NOT NULL REFERENCES public.fitness_users(id),
 PRIMARY KEY(post_id,user_id)
);
CREATE TABLE public.fitness_comments (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 post_id bigint NOT NULL REFERENCES public.fitness_posts(id),
 user_id text NOT NULL REFERENCES public.fitness_users(id),
 text text NOT NULL CHECK(char_length(text) BETWEEN 1 AND 200),
 created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX fitness_comments_post ON public.fitness_comments(post_id,id);
CREATE TABLE public.fitness_messages (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.fitness_users(id),
 text text NOT NULL CHECK(char_length(text) BETWEEN 1 AND 500),
 created timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.fitness_plans (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.fitness_users(id), day date NOT NULL,
 kind text NOT NULL CHECK(kind IN ('力量训练','跑步','骑行','瑜伽','其他运动')),
 minutes integer NOT NULL CHECK(minutes BETWEEN 1 AND 600),
 note text NOT NULL DEFAULT '' CHECK(char_length(note)<=300),
 done integer NOT NULL DEFAULT 0 CHECK(done IN (0,1))
);
CREATE INDEX fitness_plans_owner_day ON public.fitness_plans(user_id,day);
CREATE TABLE public.fitness_rate (
 bucket text PRIMARY KEY, start bigint NOT NULL, count integer NOT NULL
);
CREATE TABLE public.fitness_feedback (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.fitness_users(id),
 text text NOT NULL CHECK(char_length(text) BETWEEN 1 AND 1000),
 status text NOT NULL DEFAULT 'open' CHECK(status IN ('open','resolved')),
 created bigint NOT NULL
);
CREATE TABLE public.fitness_audit (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 actor_id text, action text NOT NULL, target_id text, created bigint NOT NULL
);
-- Browsers must use the authenticated application backend, never direct tables.
DO $isolate$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['fitness_users','fitness_sessions','fitness_photos','fitness_posts','fitness_likes','fitness_comments','fitness_messages','fitness_plans','fitness_rate','fitness_feedback','fitness_audit'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC, anon, authenticated',t);
  EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.%I TO service_role',t);
 END LOOP;
END $isolate$;
GRANT USAGE, SELECT ON SEQUENCE public.fitness_posts_id_seq, public.fitness_comments_id_seq,
 public.fitness_messages_id_seq, public.fitness_plans_id_seq, public.fitness_feedback_id_seq,
 public.fitness_audit_id_seq TO service_role;
-- No existing user records or photos are uploaded by this migration.

-- Photos belong to the meal, never to a circle or the public workout photo store.
DO $meals$
DECLARE prefix text;
BEGIN
 FOREACH prefix IN ARRAY ARRAY['fitness_', 'moveclub_live_'] LOOP
  IF to_regclass('public.' || prefix || 'users') IS NULL THEN CONTINUE; END IF;
  EXECUTE format('CREATE TABLE public.%I (
    id text PRIMARY KEY,
    user_id text NOT NULL REFERENCES public.%I(id) ON DELETE CASCADE,
    day date NOT NULL, slot smallint NOT NULL CHECK (slot BETWEEN 0 AND 3),
    items jsonb NOT NULL, photo text NOT NULL DEFAULT '''' CHECK(length(photo)<=700000),
    created bigint NOT NULL
  )', prefix||'meals',prefix||'users');
  EXECUTE format('CREATE INDEX ON public.%I(user_id,day,created)',prefix||'meals');
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',prefix||'meals');
  EXECUTE format('REVOKE ALL ON public.%I FROM PUBLIC,anon,authenticated',prefix||'meals');
  EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON public.%I TO service_role',prefix||'meals');
 END LOOP;
END $meals$;
NOTIFY pgrst, 'reload schema';

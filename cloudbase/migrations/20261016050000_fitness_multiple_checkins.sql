-- Keep every workout; attendance is counted by distinct day in application summaries.
ALTER TABLE public.fitness_posts DROP CONSTRAINT fitness_posts_user_id_day_key;
CREATE INDEX fitness_posts_owner_day ON public.fitness_posts(user_id,day DESC,id DESC);

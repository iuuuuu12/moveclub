-- Independent empty live business tables within the existing paid environment.
-- Historical fitness_* and unrelated billiards objects are not modified.

-- Source: 20261015172000_fitness_initial_schema.sql sha256=f64fb523c8ec6396aafdfade9a5bd468bc0afdb6d27dd744f5c6f822fb67b423

-- Fitness data is isolated by prefix. Never modifies existing billiards tables.
CREATE TABLE public.moveclub_live_users (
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
CREATE TABLE public.moveclub_live_sessions (
 token_hash text PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 created bigint NOT NULL, expires bigint NOT NULL, client text NOT NULL
);
CREATE INDEX moveclub_live_sessions_owner ON public.moveclub_live_sessions(user_id);
CREATE INDEX moveclub_live_sessions_expiry ON public.moveclub_live_sessions(expires);
CREATE TABLE public.moveclub_live_photos (
 id text PRIMARY KEY, user_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 mime text NOT NULL CHECK(mime IN ('image/jpeg','image/png')),
 storage_key text NOT NULL UNIQUE, size integer NOT NULL CHECK(size BETWEEN 1 AND 5242880),
 created bigint NOT NULL
);
CREATE TABLE public.moveclub_live_posts (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 kind text NOT NULL CHECK(kind IN ('力量训练','跑步','骑行','瑜伽','其他运动')),
 minutes integer NOT NULL CHECK(minutes BETWEEN 1 AND 600),
 note text NOT NULL DEFAULT '' CHECK(char_length(note)<=300),
 photo text NOT NULL REFERENCES public.moveclub_live_photos(id),
 created timestamptz NOT NULL DEFAULT now(), day date NOT NULL,
 UNIQUE(user_id,day)
);
CREATE INDEX moveclub_live_posts_day ON public.moveclub_live_posts(day,id DESC);
CREATE TABLE public.moveclub_live_likes (
 post_id bigint NOT NULL REFERENCES public.moveclub_live_posts(id),
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 PRIMARY KEY(post_id,user_id)
);
CREATE TABLE public.moveclub_live_comments (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 post_id bigint NOT NULL REFERENCES public.moveclub_live_posts(id),
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 text text NOT NULL CHECK(char_length(text) BETWEEN 1 AND 200),
 created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX moveclub_live_comments_post ON public.moveclub_live_comments(post_id,id);
CREATE TABLE public.moveclub_live_messages (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 text text NOT NULL CHECK(char_length(text) BETWEEN 1 AND 500),
 created timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.moveclub_live_plans (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id), day date NOT NULL,
 kind text NOT NULL CHECK(kind IN ('力量训练','跑步','骑行','瑜伽','其他运动')),
 minutes integer NOT NULL CHECK(minutes BETWEEN 1 AND 600),
 note text NOT NULL DEFAULT '' CHECK(char_length(note)<=300),
 done integer NOT NULL DEFAULT 0 CHECK(done IN (0,1))
);
CREATE INDEX moveclub_live_plans_owner_day ON public.moveclub_live_plans(user_id,day);
CREATE TABLE public.moveclub_live_rate (
 bucket text PRIMARY KEY, start bigint NOT NULL, count integer NOT NULL
);
CREATE TABLE public.moveclub_live_feedback (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 text text NOT NULL CHECK(char_length(text) BETWEEN 1 AND 1000),
 status text NOT NULL DEFAULT 'open' CHECK(status IN ('open','resolved')),
 created bigint NOT NULL
);
CREATE TABLE public.moveclub_live_audit (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 actor_id text, action text NOT NULL, target_id text, created bigint NOT NULL
);
-- Browsers must use the authenticated application backend, never direct tables.
DO $isolate$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['moveclub_live_users','moveclub_live_sessions','moveclub_live_photos','moveclub_live_posts','moveclub_live_likes','moveclub_live_comments','moveclub_live_messages','moveclub_live_plans','moveclub_live_rate','moveclub_live_feedback','moveclub_live_audit'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC, anon, authenticated',t);
  EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.%I TO service_role',t);
 END LOOP;
END $isolate$;
GRANT USAGE, SELECT ON SEQUENCE public.moveclub_live_posts_id_seq, public.moveclub_live_comments_id_seq,
 public.moveclub_live_messages_id_seq, public.moveclub_live_plans_id_seq, public.moveclub_live_feedback_id_seq,
 public.moveclub_live_audit_id_seq TO service_role;
-- No existing user records or photos are uploaded by this migration.


-- Source: 20261015173000_fitness_backend_transactions.sql sha256=d92b4e75bce874938e20a26e6bbe4d3bf74928aefcddcd54db6c4cb1753717c7

-- Initial friend-test photos stay in persistent PostgreSQL, behind app auth.
-- Move bytes to a dedicated object-storage bucket before expanding test capacity.
ALTER TABLE public.moveclub_live_photos ADD COLUMN data text NOT NULL DEFAULT '';
ALTER TABLE public.moveclub_live_photos ADD CONSTRAINT moveclub_live_photo_data_limit CHECK(octet_length(data)<=6990508);
CREATE FUNCTION public.moveclub_live_rate_limit(p_bucket text,p_limit integer,p_window integer)
RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE n integer; stamp bigint:=extract(epoch from now())::bigint;
BEGIN
 INSERT INTO moveclub_live_rate(bucket,start,count) VALUES(p_bucket,stamp,1)
 ON CONFLICT(bucket) DO UPDATE SET
 count=CASE WHEN stamp-moveclub_live_rate.start>=p_window THEN 1 ELSE moveclub_live_rate.count+1 END,
 start=CASE WHEN stamp-moveclub_live_rate.start>=p_window THEN stamp ELSE moveclub_live_rate.start END
 RETURNING count INTO n;
 DELETE FROM moveclub_live_rate WHERE start<stamp-86400;
 RETURN n>p_limit;
END $$;
CREATE FUNCTION public.moveclub_live_account_action(p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u moveclub_live_users; target moveclub_live_users; stamp bigint:=extract(epoch from now())::bigint; act text;
BEGIN
 IF p_action='register' THEN
  INSERT INTO moveclub_live_users(id,name,username,password_hash,recovery_hash,created_at)
   VALUES(p->>'id',p->>'name',p->>'username',p->>'password_hash',p->>'recovery_hash',stamp) RETURNING * INTO u;
  act:='account.register';
 ELSE
  SELECT * INTO u FROM moveclub_live_users WHERE id=p->>'id' FOR UPDATE;
  IF NOT FOUND OR u.status<>'active' THEN RETURN jsonb_build_object('error','账号暂不可用');END IF;
  IF p_action='recover' THEN
   IF u.recovery_hash<>p->>'expected_hash' THEN RETURN jsonb_build_object('error','账号或恢复码无效');END IF;
   UPDATE moveclub_live_users SET password_hash=p->>'password_hash',recovery_hash=p->>'recovery_hash' WHERE id=u.id;
   DELETE FROM moveclub_live_sessions WHERE user_id=u.id;act:='account.recover';
  ELSE
   IF u.password_hash<>p->>'expected_hash' THEN RETURN jsonb_build_object('error','账号已更新，请重新登录');END IF;
   IF p_action='password' THEN
    UPDATE moveclub_live_users SET password_hash=p->>'password_hash' WHERE id=u.id;
    DELETE FROM moveclub_live_sessions WHERE user_id=u.id;act:='account.password';
   ELSIF p_action='rotate' THEN
    UPDATE moveclub_live_users SET recovery_hash=p->>'recovery_hash' WHERE id=u.id;act:='account.recovery.rotate';
   ELSIF p_action='login' THEN act:='account.login';
   ELSIF p_action='admin_status' THEN
    IF u.role<>'admin' THEN RETURN jsonb_build_object('error','无管理员权限');END IF;
    SELECT * INTO target FROM moveclub_live_users WHERE id=p->>'target_id' FOR UPDATE;
    IF NOT FOUND OR target.role='admin' OR target.id=u.id OR p->>'status' NOT IN ('active','disabled') THEN RETURN jsonb_build_object('error','用户或状态无效');END IF;
    UPDATE moveclub_live_users SET status=p->>'status' WHERE id=target.id;
    IF p->>'status'='disabled' THEN DELETE FROM moveclub_live_sessions WHERE user_id=target.id;END IF;
    act:='admin.user.'||(p->>'status');
   ELSE RAISE EXCEPTION 'unsupported account action'; END IF;
  END IF;
 END IF;
 IF p_action IN ('register','login','password') THEN
  DELETE FROM moveclub_live_sessions WHERE expires<=stamp;
  INSERT INTO moveclub_live_sessions(token_hash,user_id,created,expires,client)
   VALUES(p->>'token_hash',u.id,stamp,stamp+604800,p->>'client');
 END IF;
 INSERT INTO moveclub_live_audit(actor_id,action,target_id,created) VALUES(u.id,act,coalesce(p->>'target_id',u.id),stamp);
 RETURN jsonb_build_object('ok',true);
END $$;
CREATE FUNCTION public.moveclub_live_toggle_like(p_post bigint,p_user text)
RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
BEGIN
 -- Serialize per post so simultaneous toggles cannot race.
 PERFORM 1 FROM moveclub_live_posts WHERE id=p_post FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'post not found';END IF;
 DELETE FROM moveclub_live_likes WHERE post_id=p_post AND user_id=p_user;
 IF FOUND THEN RETURN false;END IF;
 INSERT INTO moveclub_live_likes VALUES(p_post,p_user); RETURN true;
END $$;
REVOKE ALL ON FUNCTION public.moveclub_live_rate_limit(text,integer,integer),public.moveclub_live_account_action(text,jsonb),public.moveclub_live_toggle_like(bigint,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.moveclub_live_rate_limit(text,integer,integer),public.moveclub_live_account_action(text,jsonb),public.moveclub_live_toggle_like(bigint,text) TO service_role;


-- Source: 20261016010000_fitness_circles.sql sha256=0f78b1929e77c7a3a03fa08e71fa0bb2aa4f7293b4694e165fa799468a2ac8c1

CREATE TABLE public.moveclub_live_circles (
 id text PRIMARY KEY, name text NOT NULL CHECK(char_length(name) BETWEEN 1 AND 24),
 description text NOT NULL DEFAULT '' CHECK(char_length(description)<=120),
 owner_id text REFERENCES public.moveclub_live_users(id), invite_code text UNIQUE NOT NULL,
 discoverable boolean NOT NULL DEFAULT true,
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','frozen')),
 created bigint NOT NULL DEFAULT extract(epoch from now())::bigint
);
CREATE TABLE public.moveclub_live_memberships (
 circle_id text NOT NULL REFERENCES public.moveclub_live_circles(id), user_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 role text NOT NULL DEFAULT 'member' CHECK(role IN ('owner','member')),
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','removed')),
 joined_at bigint NOT NULL DEFAULT extract(epoch from now())::bigint, joined_message_id bigint NOT NULL DEFAULT 0,
 PRIMARY KEY(circle_id,user_id)
);
CREATE INDEX moveclub_live_memberships_user ON public.moveclub_live_memberships(user_id,status);
CREATE TABLE public.moveclub_live_post_circles (
 circle_id text NOT NULL REFERENCES public.moveclub_live_circles(id), post_id bigint NOT NULL REFERENCES public.moveclub_live_posts(id),
 hidden boolean NOT NULL DEFAULT false, shared_at bigint NOT NULL DEFAULT extract(epoch from now())::bigint,
 PRIMARY KEY(circle_id,post_id)
);
CREATE INDEX moveclub_live_post_circles_post ON public.moveclub_live_post_circles(post_id);
INSERT INTO public.moveclub_live_circles(id,name,description,owner_id,invite_code)
 VALUES('legacy-friends','MOVE CLUB 体验圈','一起练，从今天的一小步开始。',
 (SELECT id FROM public.moveclub_live_users WHERE username='huohuo'),'friends1');
INSERT INTO public.moveclub_live_memberships(circle_id,user_id,role,joined_at)
 SELECT 'legacy-friends',id,CASE WHEN username='huohuo' THEN 'owner' ELSE 'member' END,0 FROM public.moveclub_live_users;
INSERT INTO public.moveclub_live_post_circles(circle_id,post_id) SELECT 'legacy-friends',id FROM public.moveclub_live_posts;
ALTER TABLE public.moveclub_live_messages ADD COLUMN circle_id text REFERENCES public.moveclub_live_circles(id);
UPDATE public.moveclub_live_messages SET circle_id='legacy-friends';
ALTER TABLE public.moveclub_live_messages ALTER COLUMN circle_id SET NOT NULL;
ALTER TABLE public.moveclub_live_messages ADD COLUMN hidden boolean NOT NULL DEFAULT false;
CREATE INDEX moveclub_live_messages_circle ON public.moveclub_live_messages(circle_id,id DESC);
ALTER TABLE public.moveclub_live_comments ADD COLUMN circle_id text REFERENCES public.moveclub_live_circles(id);
UPDATE public.moveclub_live_comments SET circle_id='legacy-friends';
ALTER TABLE public.moveclub_live_comments ALTER COLUMN circle_id SET NOT NULL;
ALTER TABLE public.moveclub_live_comments ADD COLUMN hidden boolean NOT NULL DEFAULT false;
CREATE INDEX moveclub_live_comments_circle ON public.moveclub_live_comments(circle_id,post_id,id);
ALTER TABLE public.moveclub_live_likes ADD COLUMN circle_id text REFERENCES public.moveclub_live_circles(id);
UPDATE public.moveclub_live_likes SET circle_id='legacy-friends';
ALTER TABLE public.moveclub_live_likes ALTER COLUMN circle_id SET NOT NULL;
ALTER TABLE public.moveclub_live_likes DROP CONSTRAINT moveclub_live_likes_pkey;
ALTER TABLE public.moveclub_live_likes ADD PRIMARY KEY(post_id,user_id,circle_id);
DO $$ DECLARE t text;BEGIN
 FOREACH t IN ARRAY ARRAY['moveclub_live_circles','moveclub_live_memberships','moveclub_live_post_circles'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,anon,authenticated',t);
  EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON TABLE public.%I TO service_role',t);
 END LOOP;
END $$;
-- Leave prior binary-compatible account RPC available; new registration is atomic with membership.
CREATE FUNCTION public.moveclub_live_register_circle(p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE cid text;result jsonb;
BEGIN
 IF coalesce(p->>'circle_invite','')<>'' THEN
  SELECT id INTO cid FROM moveclub_live_circles WHERE invite_code=lower(p->>'circle_invite') AND status='active' FOR UPDATE;
  IF NOT FOUND THEN RETURN jsonb_build_object('error','圈子邀请码无效或圈子已冻结','status',400);END IF;
  IF (SELECT count(*) FROM moveclub_live_memberships WHERE circle_id=cid AND status='active')>=200 THEN RETURN jsonb_build_object('error','圈子人数已达内测上限','status',409);END IF;
 END IF;
 result:=moveclub_live_account_action('register',p);
 IF result ? 'error' THEN RETURN result;END IF;
 IF cid IS NOT NULL THEN INSERT INTO moveclub_live_memberships(circle_id,user_id,joined_message_id) VALUES(cid,p->>'id',coalesce((SELECT max(id) FROM moveclub_live_messages WHERE circle_id=cid),0));END IF;
 RETURN result;
END $$;
CREATE FUNCTION public.moveclub_live_circle_action(p_actor text,p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u moveclub_live_users;c moveclub_live_circles;m moveclub_live_memberships;target moveclub_live_memberships;post moveclub_live_posts;cid text:=p->>'circle_id'; n integer;kind text;ident bigint;flag boolean;
BEGIN
 SELECT * INTO u FROM moveclub_live_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 IF p_action='private_post' THEN
  IF NOT EXISTS(SELECT 1 FROM moveclub_live_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
  PERFORM set_config('fitness.post_scope','private',true);
  INSERT INTO moveclub_live_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
  RETURN jsonb_build_object('ok',true,'post_id',post.id);
 ELSIF p_action='create' THEN
  IF (SELECT count(*) FROM moveclub_live_circles WHERE owner_id=u.id)>=5 OR (SELECT count(*) FROM moveclub_live_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达圈子内测数量上限','status',409);END IF;
  INSERT INTO moveclub_live_circles(id,name,description,owner_id,invite_code,discoverable)
   VALUES(cid,p->>'name',p->>'description',u.id,p->>'invite_code',(p->>'discoverable')::boolean);
  INSERT INTO moveclub_live_memberships(circle_id,user_id,role) VALUES(cid,u.id,'owner');
 ELSE
  IF p_action='join' AND coalesce(p->>'invite','')<>'' THEN
   SELECT * INTO c FROM moveclub_live_circles WHERE invite_code=lower(p->>'invite') FOR UPDATE;cid:=c.id;
  ELSE SELECT * INTO c FROM moveclub_live_circles WHERE id=cid FOR UPDATE;END IF;
  IF c.id IS NULL THEN RETURN jsonb_build_object('error','圈子不存在或邀请码无效','status',404);END IF;
  SELECT * INTO m FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=u.id;
  IF p_action='join' THEN
   IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，暂不能加入','status',409);END IF;
   IF coalesce(p->>'invite','')='' AND NOT c.discoverable THEN RETURN jsonb_build_object('error','私密圈子需要邀请码','status',403);END IF;
   IF m.status='removed' THEN RETURN jsonb_build_object('error','你已被移出此圈子，请联系群主恢复','status',403);END IF;
   IF m.status='active' THEN RETURN jsonb_build_object('ok',true,'circle_id',cid);END IF;
   IF (SELECT count(*) FROM moveclub_live_memberships WHERE circle_id=cid AND status='active')>=200 OR (SELECT count(*) FROM moveclub_live_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达内测人数或圈子数量上限','status',409);END IF;
   INSERT INTO moveclub_live_memberships(circle_id,user_id,joined_message_id) VALUES(cid,u.id,coalesce((SELECT max(id) FROM moveclub_live_messages WHERE circle_id=cid),0));
  ELSIF p_action='leave' THEN
   IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','你不在此圈子','status',403);END IF;
   IF c.owner_id=u.id THEN RETURN jsonb_build_object('error','群主不能直接退出自己创建的圈子','status',409);END IF;
   DELETE FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=u.id;
  ELSE
   IF p_action IN ('post','message','comment','like','share') THEN
    IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','请先加入此圈子','status',403);END IF;
    IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，当前只可浏览','status',409);END IF;
    IF p_action='post' THEN
     IF NOT EXISTS(SELECT 1 FROM moveclub_live_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
     PERFORM set_config('fitness.post_scope',cid,true);
     INSERT INTO moveclub_live_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
     INSERT INTO moveclub_live_post_circles(circle_id,post_id) VALUES(cid,post.id);
    ELSIF p_action='message' THEN
     INSERT INTO moveclub_live_messages(user_id,text,circle_id) VALUES(u.id,p->>'text',cid);
    ELSE
     ident:=(p->>'post_id')::bigint;
     IF p_action='share' THEN
      IF NOT EXISTS(SELECT 1 FROM moveclub_live_posts WHERE id=ident AND user_id=u.id) THEN RETURN jsonb_build_object('error','只能分享自己的打卡','status',403);END IF;
      IF EXISTS(SELECT 1 FROM moveclub_live_post_circles WHERE circle_id=cid AND post_id=ident AND hidden) THEN RETURN jsonb_build_object('error','该内容已被管理隐藏','status',403);END IF;
      INSERT INTO moveclub_live_post_circles(circle_id,post_id) VALUES(cid,ident) ON CONFLICT DO NOTHING;
     ELSE
      IF NOT EXISTS(SELECT 1 FROM moveclub_live_post_circles WHERE circle_id=cid AND post_id=ident AND NOT hidden) THEN RETURN jsonb_build_object('error','打卡不在当前圈子或已隐藏','status',404);END IF;
      IF p_action='comment' THEN INSERT INTO moveclub_live_comments(post_id,user_id,text,circle_id) VALUES(ident,u.id,p->>'text',cid);
      ELSE
       DELETE FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id;
       IF NOT FOUND THEN INSERT INTO moveclub_live_likes(post_id,user_id,circle_id) VALUES(ident,u.id,cid);END IF;
      END IF;
     END IF;
    END IF;
   ELSE
    IF c.owner_id IS DISTINCT FROM u.id AND u.role<>'admin' THEN RETURN jsonb_build_object('error','仅群主或平台管理员可管理此圈子','status',403);END IF;
    IF c.status<>'active' AND u.role<>'admin' THEN RETURN jsonb_build_object('error','圈子已冻结，请联系平台管理员','status',409);END IF;
    IF p_action='update' THEN
     UPDATE moveclub_live_circles SET name=p->>'name',description=p->>'description',discoverable=(p->>'discoverable')::boolean WHERE id=cid;
    ELSIF p_action='rotate' THEN UPDATE moveclub_live_circles SET invite_code=p->>'invite_code' WHERE id=cid;
    ELSIF p_action='status' THEN
     IF u.role<>'admin' OR p->>'status' NOT IN ('active','frozen') THEN RETURN jsonb_build_object('error','无平台管理权限','status',403);END IF;
     UPDATE moveclub_live_circles SET status=p->>'status' WHERE id=cid;
    ELSIF p_action='member' THEN
     SELECT * INTO target FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=p->>'user_id';
     IF target.user_id IS NULL OR target.user_id=c.owner_id OR target.role='owner' OR p->>'status' NOT IN ('active','removed') THEN RETURN jsonb_build_object('error','成员或状态无效，不能移除群主','status',400);END IF;
     IF p->>'status'='active' AND (SELECT count(*) FROM moveclub_live_memberships WHERE circle_id=cid AND status='active')>=200 THEN RETURN jsonb_build_object('error','圈子人数已达内测上限','status',409);END IF;
     UPDATE moveclub_live_memberships SET status=p->>'status',joined_message_id=CASE WHEN p->>'status'='active' AND target.status='removed' THEN coalesce((SELECT max(id) FROM moveclub_live_messages WHERE circle_id=cid),0) ELSE joined_message_id END WHERE circle_id=cid AND user_id=target.user_id;
    ELSIF p_action='moderate' THEN
     kind:=p->>'kind';ident:=(p->>'id')::bigint;flag:=(p->>'hidden')::boolean;
     IF kind='posts' THEN UPDATE moveclub_live_post_circles SET hidden=flag WHERE circle_id=cid AND post_id=ident;
     ELSIF kind='messages' THEN UPDATE moveclub_live_messages SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSIF kind='comments' THEN UPDATE moveclub_live_comments SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSE RETURN jsonb_build_object('error','内容类型无效','status',400);END IF;
     GET DIAGNOSTICS n=ROW_COUNT;
     IF n=0 THEN RETURN jsonb_build_object('error','内容不在此圈子','status',404);END IF;
    ELSE RAISE EXCEPTION 'unsupported circle action';END IF;
   END IF;
  END IF;
 END IF;
 IF p_action NOT IN ('post','message','comment','like','share') THEN
  INSERT INTO moveclub_live_audit(actor_id,action,target_id,created) VALUES(u.id,'circle.'||p_action,cid,extract(epoch from now())::bigint);
 END IF;
 RETURN jsonb_build_object('ok',true,'circle_id',cid);
END $$;
REVOKE ALL ON FUNCTION public.moveclub_live_register_circle(jsonb),public.moveclub_live_circle_action(text,text,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.moveclub_live_register_circle(jsonb),public.moveclub_live_circle_action(text,text,jsonb) TO service_role;
-- Rolling-deploy compatibility for the prior single-circle service.
ALTER TABLE public.moveclub_live_messages ALTER COLUMN circle_id SET DEFAULT 'legacy-friends';
ALTER TABLE public.moveclub_live_comments ALTER COLUMN circle_id SET DEFAULT 'legacy-friends';
ALTER TABLE public.moveclub_live_likes ALTER COLUMN circle_id SET DEFAULT 'legacy-friends';
CREATE FUNCTION public.moveclub_live_legacy_post_share() RETURNS trigger LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
BEGIN
 IF current_setting('fitness.post_scope',true) IS NULL THEN
  INSERT INTO moveclub_live_post_circles(circle_id,post_id) VALUES('legacy-friends',NEW.id);
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER moveclub_live_legacy_post_share AFTER INSERT ON public.moveclub_live_posts FOR EACH ROW EXECUTE FUNCTION public.moveclub_live_legacy_post_share();
CREATE OR REPLACE FUNCTION public.moveclub_live_toggle_like(p_post bigint,p_user text) RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE result jsonb;
BEGIN
 result:=moveclub_live_circle_action(p_user,'like',jsonb_build_object('circle_id','legacy-friends','post_id',p_post));
 IF result ? 'error' THEN RAISE EXCEPTION 'circle access denied';END IF;
 RETURN EXISTS(SELECT 1 FROM moveclub_live_likes WHERE post_id=p_post AND user_id=p_user AND circle_id='legacy-friends');
END $$;


-- Source: 20261016020000_fitness_social.sql sha256=88a2eab35d8688fff29ed6f0396dff5ece1d1e588396c917a1cca5ae29dde5ca

ALTER TABLE public.moveclub_live_posts DROP CONSTRAINT moveclub_live_posts_kind_check;
ALTER TABLE public.moveclub_live_posts ADD CONSTRAINT moveclub_live_posts_kind_check CHECK(char_length(btrim(kind)) BETWEEN 1 AND 32);
ALTER TABLE public.moveclub_live_plans DROP CONSTRAINT moveclub_live_plans_kind_check;
ALTER TABLE public.moveclub_live_plans ADD CONSTRAINT moveclub_live_plans_kind_check CHECK(char_length(btrim(kind)) BETWEEN 1 AND 32);
ALTER TABLE public.moveclub_live_comments ADD COLUMN parent_id bigint REFERENCES public.moveclub_live_comments(id);
CREATE INDEX moveclub_live_comments_parent ON public.moveclub_live_comments(parent_id);
CREATE TABLE public.moveclub_live_friend_requests (
 id text PRIMARY KEY,sender_id text NOT NULL REFERENCES public.moveclub_live_users(id),recipient_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','declined','cancelled')),
 created bigint NOT NULL DEFAULT extract(epoch from now())::bigint,updated bigint NOT NULL DEFAULT extract(epoch from now())::bigint,
 CHECK(sender_id<>recipient_id)
);
CREATE UNIQUE INDEX moveclub_live_friend_requests_pending ON public.moveclub_live_friend_requests(least(sender_id,recipient_id),greatest(sender_id,recipient_id)) WHERE status='pending';
CREATE INDEX moveclub_live_friend_requests_inbox ON public.moveclub_live_friend_requests(recipient_id,status,created DESC);
CREATE TABLE public.moveclub_live_friendships (
 user_low text NOT NULL REFERENCES public.moveclub_live_users(id),user_high text NOT NULL REFERENCES public.moveclub_live_users(id),
 created bigint NOT NULL DEFAULT extract(epoch from now())::bigint,PRIMARY KEY(user_low,user_high),CHECK(user_low<user_high)
);
CREATE TABLE public.moveclub_live_direct_messages (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,sender_id text NOT NULL REFERENCES public.moveclub_live_users(id),recipient_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 text text NOT NULL CHECK(char_length(text) BETWEEN 1 AND 1000),created timestamptz NOT NULL DEFAULT now(),CHECK(sender_id<>recipient_id)
);
CREATE INDEX moveclub_live_dm_sender ON public.moveclub_live_direct_messages(sender_id,recipient_id,id DESC);
CREATE INDEX moveclub_live_dm_recipient ON public.moveclub_live_direct_messages(recipient_id,sender_id,id DESC);
DO $$ DECLARE t text;BEGIN
 FOREACH t IN ARRAY ARRAY['moveclub_live_friend_requests','moveclub_live_friendships','moveclub_live_direct_messages'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,anon,authenticated',t);
  EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON TABLE public.%I TO service_role',t);
 END LOOP;
END $$;
GRANT USAGE,SELECT ON SEQUENCE public.moveclub_live_direct_messages_id_seq TO service_role;
CREATE FUNCTION public.moveclub_live_friend_action(p_actor text,p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE peer text:=p->>'user_id';r moveclub_live_friend_requests;msg moveclub_live_direct_messages;lo text;hi text;peer_status text;
BEGIN
 IF p_action IN ('accept','decline','cancel') THEN
  SELECT * INTO r FROM moveclub_live_friend_requests WHERE id=p->>'request_id';
  IF r.id IS NULL THEN RETURN jsonb_build_object('error','好友申请不存在','status',404);END IF;
  IF (p_action IN ('accept','decline') AND r.recipient_id<>p_actor) OR (p_action='cancel' AND r.sender_id<>p_actor) THEN RETURN jsonb_build_object('error','无权处理这条申请','status',403);END IF;
  peer:=CASE WHEN r.sender_id=p_actor THEN r.recipient_id ELSE r.sender_id END;
 END IF;
 IF peer IS NULL OR peer=p_actor THEN RETURN jsonb_build_object('error','好友用户无效','status',400);END IF;
 PERFORM id FROM moveclub_live_users WHERE id IN (p_actor,peer) ORDER BY id FOR UPDATE;
 IF NOT EXISTS(SELECT 1 FROM moveclub_live_users WHERE id=p_actor AND status='active') THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 SELECT status INTO peer_status FROM moveclub_live_users WHERE id=peer;
 IF peer_status IS NULL OR (peer_status<>'active' AND p_action<>'remove') THEN RETURN jsonb_build_object('error','对方账号暂不可用','status',404);END IF;
 lo:=least(p_actor,peer);hi:=greatest(p_actor,peer);
 IF p_action='request' THEN
  IF EXISTS(SELECT 1 FROM moveclub_live_friendships WHERE user_low=lo AND user_high=hi) THEN RETURN jsonb_build_object('ok',true,'alreadyFriends',true);END IF;
  SELECT * INTO r FROM moveclub_live_friend_requests WHERE least(sender_id,recipient_id)=lo AND greatest(sender_id,recipient_id)=hi AND status='pending';
  IF r.id IS NOT NULL THEN
   IF r.sender_id=peer THEN RETURN jsonb_build_object('error','对方已发来申请，请在好友申请中接受','status',409);END IF;
   RETURN jsonb_build_object('ok',true,'request_id',r.id);
  END IF;
  IF (SELECT count(*) FROM moveclub_live_friend_requests WHERE sender_id=p_actor AND status='pending')>=50 THEN RETURN jsonb_build_object('error','待处理好友申请过多','status',409);END IF;
  INSERT INTO moveclub_live_friend_requests(id,sender_id,recipient_id) VALUES(p->>'id',p_actor,peer) RETURNING * INTO r;
  RETURN jsonb_build_object('ok',true,'request_id',r.id);
 ELSIF p_action IN ('accept','decline','cancel') THEN
  SELECT * INTO r FROM moveclub_live_friend_requests WHERE id=r.id FOR UPDATE;
  IF r.status<>'pending' THEN RETURN jsonb_build_object('error','该申请已处理，请刷新','status',409);END IF;
  IF p_action='accept' THEN
   IF (SELECT count(*) FROM moveclub_live_friendships WHERE user_low=p_actor OR user_high=p_actor)>=200 OR (SELECT count(*) FROM moveclub_live_friendships WHERE user_low=peer OR user_high=peer)>=200 THEN RETURN jsonb_build_object('error','已达好友内测数量上限','status',409);END IF;
   INSERT INTO moveclub_live_friendships(user_low,user_high) VALUES(lo,hi) ON CONFLICT DO NOTHING;
  END IF;
  UPDATE moveclub_live_friend_requests SET status=CASE p_action WHEN 'accept' THEN 'accepted' WHEN 'decline' THEN 'declined' ELSE 'cancelled' END,updated=extract(epoch from now())::bigint WHERE id=r.id;
 ELSIF p_action='remove' THEN
  DELETE FROM moveclub_live_friendships WHERE user_low=lo AND user_high=hi;
 ELSIF p_action='message' THEN
  IF NOT EXISTS(SELECT 1 FROM moveclub_live_friendships WHERE user_low=lo AND user_high=hi) THEN RETURN jsonb_build_object('error','请先成为好友再私聊','status',403);END IF;
  INSERT INTO moveclub_live_direct_messages(sender_id,recipient_id,text) VALUES(p_actor,peer,p->>'text') RETURNING * INTO msg;
  RETURN jsonb_build_object('ok',true,'message',to_jsonb(msg));
 ELSE RAISE EXCEPTION 'unsupported friend action';END IF;
 RETURN jsonb_build_object('ok',true);
END $$;
REVOKE ALL ON FUNCTION public.moveclub_live_friend_action(text,text,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.moveclub_live_friend_action(text,text,jsonb) TO service_role;

CREATE OR REPLACE FUNCTION public.moveclub_live_circle_action(p_actor text,p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u moveclub_live_users;c moveclub_live_circles;m moveclub_live_memberships;target moveclub_live_memberships;post moveclub_live_posts;reply moveclub_live_comments;cid text:=p->>'circle_id'; n integer;kind text;ident bigint;flag boolean;
BEGIN
 SELECT * INTO u FROM moveclub_live_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 IF p_action='private_post' THEN
  IF NOT EXISTS(SELECT 1 FROM moveclub_live_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
  PERFORM set_config('fitness.post_scope','private',true);
  INSERT INTO moveclub_live_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
  RETURN jsonb_build_object('ok',true,'post_id',post.id);
 ELSIF p_action='create' THEN
  IF (SELECT count(*) FROM moveclub_live_circles WHERE owner_id=u.id)>=5 OR (SELECT count(*) FROM moveclub_live_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达圈子内测数量上限','status',409);END IF;
  INSERT INTO moveclub_live_circles(id,name,description,owner_id,invite_code,discoverable)
   VALUES(cid,p->>'name',p->>'description',u.id,p->>'invite_code',(p->>'discoverable')::boolean);
  INSERT INTO moveclub_live_memberships(circle_id,user_id,role) VALUES(cid,u.id,'owner');
 ELSE
  IF p_action='join' AND coalesce(p->>'invite','')<>'' THEN
   SELECT * INTO c FROM moveclub_live_circles WHERE invite_code=lower(p->>'invite') FOR UPDATE;cid:=c.id;
  ELSE SELECT * INTO c FROM moveclub_live_circles WHERE id=cid FOR UPDATE;END IF;
  IF c.id IS NULL THEN RETURN jsonb_build_object('error','圈子不存在或邀请码无效','status',404);END IF;
  SELECT * INTO m FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=u.id;
  IF p_action='join' THEN
   IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，暂不能加入','status',409);END IF;
   IF coalesce(p->>'invite','')='' AND NOT c.discoverable THEN RETURN jsonb_build_object('error','私密圈子需要邀请码','status',403);END IF;
   IF m.status='removed' THEN RETURN jsonb_build_object('error','你已被移出此圈子，请联系群主恢复','status',403);END IF;
   IF m.status='active' THEN RETURN jsonb_build_object('ok',true,'circle_id',cid);END IF;
   IF (SELECT count(*) FROM moveclub_live_memberships WHERE circle_id=cid AND status='active')>=200 OR (SELECT count(*) FROM moveclub_live_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达内测人数或圈子数量上限','status',409);END IF;
   INSERT INTO moveclub_live_memberships(circle_id,user_id,joined_message_id) VALUES(cid,u.id,coalesce((SELECT max(id) FROM moveclub_live_messages WHERE circle_id=cid),0));
  ELSIF p_action='leave' THEN
   IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','你不在此圈子','status',403);END IF;
   IF c.owner_id=u.id THEN RETURN jsonb_build_object('error','群主不能直接退出自己创建的圈子','status',409);END IF;
   DELETE FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=u.id;
  ELSE
   IF p_action IN ('post','message','comment','like','share') THEN
    IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','请先加入此圈子','status',403);END IF;
    IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，当前只可浏览','status',409);END IF;
    IF p_action='post' THEN
     IF NOT EXISTS(SELECT 1 FROM moveclub_live_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
     PERFORM set_config('fitness.post_scope',cid,true);
     INSERT INTO moveclub_live_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
     INSERT INTO moveclub_live_post_circles(circle_id,post_id) VALUES(cid,post.id);
    ELSIF p_action='message' THEN
     INSERT INTO moveclub_live_messages(user_id,text,circle_id) VALUES(u.id,p->>'text',cid);
    ELSE
     ident:=(p->>'post_id')::bigint;
     IF p_action='share' THEN
      IF NOT EXISTS(SELECT 1 FROM moveclub_live_posts WHERE id=ident AND user_id=u.id) THEN RETURN jsonb_build_object('error','只能分享自己的打卡','status',403);END IF;
      IF EXISTS(SELECT 1 FROM moveclub_live_post_circles WHERE circle_id=cid AND post_id=ident AND hidden) THEN RETURN jsonb_build_object('error','该内容已被管理隐藏','status',403);END IF;
      INSERT INTO moveclub_live_post_circles(circle_id,post_id) VALUES(cid,ident) ON CONFLICT DO NOTHING;
     ELSE
      IF NOT EXISTS(SELECT 1 FROM moveclub_live_post_circles WHERE circle_id=cid AND post_id=ident AND NOT hidden) THEN RETURN jsonb_build_object('error','打卡不在当前圈子或已隐藏','status',404);END IF;
      IF p_action='comment' THEN
       IF p->>'parent_id' IS NOT NULL AND NOT EXISTS(SELECT 1 FROM moveclub_live_comments WHERE id=(p->>'parent_id')::bigint AND post_id=ident AND circle_id=cid AND NOT hidden) THEN RETURN jsonb_build_object('error','回复的评论不存在或不在此圈子','status',404);END IF;
       INSERT INTO moveclub_live_comments(post_id,user_id,text,circle_id,parent_id) VALUES(ident,u.id,p->>'text',cid,(p->>'parent_id')::bigint) RETURNING * INTO reply;
       RETURN jsonb_build_object('ok',true,'comment',to_jsonb(reply));
      ELSE
       DELETE FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id;
       IF NOT FOUND THEN INSERT INTO moveclub_live_likes(post_id,user_id,circle_id) VALUES(ident,u.id,cid);END IF;
       RETURN jsonb_build_object('ok',true,'liked',EXISTS(SELECT 1 FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id),'likes',(SELECT count(*) FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident));
      END IF;
     END IF;
    END IF;
   ELSE
    IF c.owner_id IS DISTINCT FROM u.id AND u.role<>'admin' THEN RETURN jsonb_build_object('error','仅群主或平台管理员可管理此圈子','status',403);END IF;
    IF c.status<>'active' AND u.role<>'admin' THEN RETURN jsonb_build_object('error','圈子已冻结，请联系平台管理员','status',409);END IF;
    IF p_action='update' THEN
     UPDATE moveclub_live_circles SET name=p->>'name',description=p->>'description',discoverable=(p->>'discoverable')::boolean WHERE id=cid;
    ELSIF p_action='rotate' THEN UPDATE moveclub_live_circles SET invite_code=p->>'invite_code' WHERE id=cid;
    ELSIF p_action='status' THEN
     IF u.role<>'admin' OR p->>'status' NOT IN ('active','frozen') THEN RETURN jsonb_build_object('error','无平台管理权限','status',403);END IF;
     UPDATE moveclub_live_circles SET status=p->>'status' WHERE id=cid;
    ELSIF p_action='member' THEN
     SELECT * INTO target FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=p->>'user_id';
     IF target.user_id IS NULL OR target.user_id=c.owner_id OR target.role='owner' OR p->>'status' NOT IN ('active','removed') THEN RETURN jsonb_build_object('error','成员或状态无效，不能移除群主','status',400);END IF;
     IF p->>'status'='active' AND (SELECT count(*) FROM moveclub_live_memberships WHERE circle_id=cid AND status='active')>=200 THEN RETURN jsonb_build_object('error','圈子人数已达内测上限','status',409);END IF;
     UPDATE moveclub_live_memberships SET status=p->>'status',joined_message_id=CASE WHEN p->>'status'='active' AND target.status='removed' THEN coalesce((SELECT max(id) FROM moveclub_live_messages WHERE circle_id=cid),0) ELSE joined_message_id END WHERE circle_id=cid AND user_id=target.user_id;
    ELSIF p_action='moderate' THEN
     kind:=p->>'kind';ident:=(p->>'id')::bigint;flag:=(p->>'hidden')::boolean;
     IF kind='posts' THEN UPDATE moveclub_live_post_circles SET hidden=flag WHERE circle_id=cid AND post_id=ident;
     ELSIF kind='messages' THEN UPDATE moveclub_live_messages SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSIF kind='comments' THEN UPDATE moveclub_live_comments SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSE RETURN jsonb_build_object('error','内容类型无效','status',400);END IF;
     GET DIAGNOSTICS n=ROW_COUNT;
     IF n=0 THEN RETURN jsonb_build_object('error','内容不在此圈子','status',404);END IF;
    ELSE RAISE EXCEPTION 'unsupported circle action';END IF;
   END IF;
  END IF;
 END IF;
 IF p_action NOT IN ('post','message','comment','like','share') THEN
  INSERT INTO moveclub_live_audit(actor_id,action,target_id,created) VALUES(u.id,'circle.'||p_action,cid,extract(epoch from now())::bigint);
 END IF;
 RETURN jsonb_build_object('ok',true,'circle_id',cid);
END $$;


-- Source: 20261016050000_fitness_multiple_checkins.sql sha256=08b392b0f1f05f75b43c2ae20f4c9a5aeb301026569fe17b8950a35754bba209

-- Keep every workout; attendance is counted by distinct day in application summaries.
ALTER TABLE public.moveclub_live_posts DROP CONSTRAINT moveclub_live_posts_user_id_day_key;
CREATE INDEX moveclub_live_posts_owner_day ON public.moveclub_live_posts(user_id,day DESC,id DESC);


-- Source: 20261016070000_notifications_covers.sql sha256=a3fecf482b1b34d84c91b9700f858b7a78d010c946f092e8b4ffac8b901073fa

-- Additive MOVE CLUB migration: no existing records or shared tables changed.
ALTER TABLE public.moveclub_live_users ADD COLUMN appearance jsonb NOT NULL DEFAULT '{}'::jsonb;
CREATE TABLE public.moveclub_live_read_cursors (
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id) ON DELETE CASCADE,
 scope text NOT NULL, last_id bigint NOT NULL DEFAULT 0, PRIMARY KEY(user_id,scope)
);
CREATE TABLE public.moveclub_live_notifications (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 recipient_id text NOT NULL REFERENCES public.moveclub_live_users(id) ON DELETE CASCADE,
 actor_id text NOT NULL REFERENCES public.moveclub_live_users(id) ON DELETE CASCADE,
 circle_id text NOT NULL REFERENCES public.moveclub_live_circles(id) ON DELETE CASCADE,
 post_id bigint NOT NULL REFERENCES public.moveclub_live_posts(id) ON DELETE CASCADE,
 comment_id bigint REFERENCES public.moveclub_live_comments(id) ON DELETE CASCADE,
 kind text NOT NULL CHECK(kind IN ('like','comment','reply')), created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX moveclub_live_notifications_recipient ON public.moveclub_live_notifications(recipient_id,id DESC);
CREATE FUNCTION public.moveclub_live_notify_interaction() RETURNS trigger LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
DECLARE owner text; parent_owner text;
BEGIN
 SELECT user_id INTO owner FROM moveclub_live_posts WHERE id=NEW.post_id;
 IF TG_TABLE_NAME='moveclub_live_likes' THEN
  IF owner<>NEW.user_id THEN
   INSERT INTO moveclub_live_notifications(recipient_id,actor_id,circle_id,post_id,kind)
    VALUES(owner,NEW.user_id,NEW.circle_id,NEW.post_id,'like');
  END IF;
 ELSE
  IF NEW.parent_id IS NOT NULL THEN SELECT user_id INTO parent_owner FROM moveclub_live_comments WHERE id=NEW.parent_id; END IF;
  IF owner<>NEW.user_id THEN
   INSERT INTO moveclub_live_notifications(recipient_id,actor_id,circle_id,post_id,comment_id,kind)
    VALUES(owner,NEW.user_id,NEW.circle_id,NEW.post_id,NEW.id,CASE WHEN owner=parent_owner THEN 'reply' ELSE 'comment' END);
  END IF;
  IF parent_owner IS NOT NULL AND parent_owner<>NEW.user_id AND parent_owner<>owner THEN
   INSERT INTO moveclub_live_notifications(recipient_id,actor_id,circle_id,post_id,comment_id,kind)
    VALUES(parent_owner,NEW.user_id,NEW.circle_id,NEW.post_id,NEW.id,'reply');
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER moveclub_live_like_notice AFTER INSERT ON public.moveclub_live_likes FOR EACH ROW EXECUTE FUNCTION public.moveclub_live_notify_interaction();
CREATE TRIGGER moveclub_live_comment_notice AFTER INSERT ON public.moveclub_live_comments FOR EACH ROW EXECUTE FUNCTION public.moveclub_live_notify_interaction();
CREATE FUNCTION public.moveclub_live_mark_read(p_actor text,p_scope text,p_id bigint) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
BEGIN
 INSERT INTO moveclub_live_read_cursors(user_id,scope,last_id) VALUES(p_actor,p_scope,p_id)
 ON CONFLICT(user_id,scope) DO UPDATE SET last_id=greatest(moveclub_live_read_cursors.last_id,excluded.last_id);
 RETURN jsonb_build_object('ok',true);
END $$;
-- Counts and cursor ceilings come from permitted records only, independent of UI pagination.
CREATE FUNCTION public.moveclub_live_inbox(p_actor text) RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path=public,pg_temp AS $$
 SELECT jsonb_build_object(
 'chats',coalesce((SELECT jsonb_agg(x) FROM (
 SELECT 'dm:'||u.id AS scope,count(m.id) FILTER(WHERE m.id>coalesce(r.last_id,0) AND m.recipient_id=p_actor)::int AS unread,coalesce(max(m.id),0) AS ceiling
 FROM moveclub_live_friendships f JOIN moveclub_live_users u ON u.id=CASE WHEN f.user_low=p_actor THEN f.user_high ELSE f.user_low END AND u.status='active'
 LEFT JOIN moveclub_live_direct_messages m ON (m.sender_id=p_actor AND m.recipient_id=u.id) OR (m.sender_id=u.id AND m.recipient_id=p_actor)
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='dm:'||u.id
 WHERE p_actor IN(f.user_low,f.user_high) GROUP BY u.id,r.last_id
 UNION ALL
 SELECT 'circle:'||c.id,count(m.id) FILTER(WHERE m.id>greatest(coalesce(r.last_id,0),b.joined_message_id) AND m.user_id<>p_actor)::int,coalesce(max(m.id),0)
 FROM moveclub_live_memberships b JOIN moveclub_live_circles c ON c.id=b.circle_id
 LEFT JOIN moveclub_live_messages m ON m.circle_id=c.id AND NOT m.hidden AND m.id>b.joined_message_id
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='circle:'||c.id
 WHERE b.user_id=p_actor AND b.status='active' GROUP BY c.id,r.last_id,b.joined_message_id
 ) x),'[]'::jsonb),
 'notifications',coalesce((SELECT jsonb_agg(x ORDER BY x.id DESC) FROM (
 SELECT n.id,n.actor_id,n.circle_id,n.post_id,n.comment_id,n.kind,n.created,u.name,u.avatar,
 left(coalesce(cm.text,p.note,''),120) AS preview,n.id>coalesce(r.last_id,0) AS unread
 FROM moveclub_live_notifications n JOIN moveclub_live_users u ON u.id=n.actor_id
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN moveclub_live_posts p ON p.id=n.post_id
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='notifications'
 WHERE n.recipient_id=p_actor AND (n.comment_id IS NULL OR NOT cm.hidden)
 ORDER BY n.id DESC LIMIT 100
 ) x),'[]'::jsonb),
 'interactionUnread',(SELECT count(*) FROM moveclub_live_notifications n
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='notifications'
 WHERE n.recipient_id=p_actor AND n.id>coalesce(r.last_id,0) AND (n.comment_id IS NULL OR NOT cm.hidden)),
 'incomingCount',(SELECT count(*) FROM moveclub_live_friend_requests WHERE recipient_id=p_actor AND status='pending')
 );
$$;
DO $$ DECLARE t text;BEGIN
 FOREACH t IN ARRAY ARRAY['moveclub_live_read_cursors','moveclub_live_notifications'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,anon,authenticated',t);
  EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON TABLE public.%I TO service_role',t);
 END LOOP;
END $$;
GRANT USAGE,SELECT ON SEQUENCE public.moveclub_live_notifications_id_seq TO service_role;
REVOKE ALL ON FUNCTION public.moveclub_live_notify_interaction() FROM PUBLIC,anon,authenticated;
REVOKE ALL ON FUNCTION public.moveclub_live_mark_read(text,text,bigint),public.moveclub_live_inbox(text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.moveclub_live_mark_read(text,text,bigint),public.moveclub_live_inbox(text) TO service_role;
CREATE FUNCTION public.moveclub_live_save_appearance(p_actor text,p_slot text,p_value jsonb) RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path=public,pg_temp AS $$
 UPDATE moveclub_live_users SET appearance=jsonb_set(appearance,ARRAY[p_slot],p_value,true) WHERE id=p_actor RETURNING appearance;
$$;
REVOKE ALL ON FUNCTION public.moveclub_live_save_appearance(text,text,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.moveclub_live_save_appearance(text,text,jsonb) TO service_role;


-- Source: 20261016071000_notification_like_dedup.sql sha256=167d38438ceb0ddf9c4a43ef07fbfd2a6176f2ad92b52c9579279e8ee724580d

-- Repeated like toggles must not generate duplicate inbox entries.
CREATE UNIQUE INDEX moveclub_live_notice_like_once ON public.moveclub_live_notifications(recipient_id,actor_id,circle_id,post_id) WHERE kind='like';
CREATE OR REPLACE FUNCTION public.moveclub_live_notify_interaction() RETURNS trigger LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
DECLARE owner text; parent_owner text;
BEGIN
 SELECT user_id INTO owner FROM moveclub_live_posts WHERE id=NEW.post_id;
 IF TG_TABLE_NAME='moveclub_live_likes' THEN
  IF owner<>NEW.user_id THEN
   INSERT INTO moveclub_live_notifications(recipient_id,actor_id,circle_id,post_id,kind)
    VALUES(owner,NEW.user_id,NEW.circle_id,NEW.post_id,'like') ON CONFLICT DO NOTHING;
  END IF;
 ELSE
  IF NEW.parent_id IS NOT NULL THEN SELECT user_id INTO parent_owner FROM moveclub_live_comments WHERE id=NEW.parent_id; END IF;
  IF owner<>NEW.user_id THEN
   INSERT INTO moveclub_live_notifications(recipient_id,actor_id,circle_id,post_id,comment_id,kind)
    VALUES(owner,NEW.user_id,NEW.circle_id,NEW.post_id,NEW.id,CASE WHEN owner=parent_owner THEN 'reply' ELSE 'comment' END);
  END IF;
  IF parent_owner IS NOT NULL AND parent_owner<>NEW.user_id AND parent_owner<>owner THEN
   INSERT INTO moveclub_live_notifications(recipient_id,actor_id,circle_id,post_id,comment_id,kind)
    VALUES(parent_owner,NEW.user_id,NEW.circle_id,NEW.post_id,NEW.id,'reply');
  END IF;
 END IF;
 RETURN NEW;
END $$;


-- Source: 20261016072000_notification_receipts.sql sha256=5b2dc056573c06123285db33b756085514a4584525b8bc03b95dd2f9ff9ff9c1

-- Mark only displayed notifications read; leave older unseen pages unread.
CREATE TABLE public.moveclub_live_notification_reads (
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id) ON DELETE CASCADE,
 notification_id bigint NOT NULL REFERENCES public.moveclub_live_notifications(id) ON DELETE CASCADE,
 PRIMARY KEY(user_id,notification_id)
);
ALTER TABLE public.moveclub_live_notification_reads ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.moveclub_live_notification_reads FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON TABLE public.moveclub_live_notification_reads TO service_role;
CREATE FUNCTION public.moveclub_live_read_notifications(p_actor text,p_ids bigint[]) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
BEGIN
 INSERT INTO moveclub_live_notification_reads(user_id,notification_id)
 SELECT p_actor,id FROM moveclub_live_notifications WHERE recipient_id=p_actor AND id=ANY(p_ids)
 ON CONFLICT DO NOTHING;
 RETURN jsonb_build_object('ok',true);
END $$;
REVOKE ALL ON FUNCTION public.moveclub_live_read_notifications(text,bigint[]) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.moveclub_live_read_notifications(text,bigint[]) TO service_role;
CREATE OR REPLACE FUNCTION public.moveclub_live_inbox(p_actor text) RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path=public,pg_temp AS $$
 SELECT jsonb_build_object(
 'chats',coalesce((SELECT jsonb_agg(x) FROM (
 SELECT 'dm:'||u.id AS scope,count(m.id) FILTER(WHERE m.id>coalesce(r.last_id,0) AND m.recipient_id=p_actor)::int AS unread,coalesce(max(m.id),0) AS ceiling
 FROM moveclub_live_friendships f JOIN moveclub_live_users u ON u.id=CASE WHEN f.user_low=p_actor THEN f.user_high ELSE f.user_low END AND u.status='active'
 LEFT JOIN moveclub_live_direct_messages m ON (m.sender_id=p_actor AND m.recipient_id=u.id) OR (m.sender_id=u.id AND m.recipient_id=p_actor)
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='dm:'||u.id
 WHERE p_actor IN(f.user_low,f.user_high) GROUP BY u.id,r.last_id
 UNION ALL
 SELECT 'circle:'||c.id,count(m.id) FILTER(WHERE m.id>greatest(coalesce(r.last_id,0),b.joined_message_id) AND m.user_id<>p_actor)::int,coalesce(max(m.id),0)
 FROM moveclub_live_memberships b JOIN moveclub_live_circles c ON c.id=b.circle_id
 LEFT JOIN moveclub_live_messages m ON m.circle_id=c.id AND NOT m.hidden AND m.id>b.joined_message_id
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='circle:'||c.id
 WHERE b.user_id=p_actor AND b.status='active' GROUP BY c.id,r.last_id,b.joined_message_id
 ) x),'[]'::jsonb),
 'notifications',coalesce((SELECT jsonb_agg(x ORDER BY x.id DESC) FROM (
 SELECT n.id,n.actor_id,n.circle_id,n.post_id,n.comment_id,n.kind,n.created,u.name,u.avatar,
 left(coalesce(cm.text,p.note,''),120) AS preview,r.notification_id IS NULL AS unread
 FROM moveclub_live_notifications n JOIN moveclub_live_users u ON u.id=n.actor_id
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN moveclub_live_posts p ON p.id=n.post_id
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND (n.comment_id IS NULL OR NOT cm.hidden)
 ORDER BY n.id DESC LIMIT 100
 ) x),'[]'::jsonb),
 'interactionUnread',(SELECT count(*) FROM moveclub_live_notifications n
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND r.notification_id IS NULL AND (n.comment_id IS NULL OR NOT cm.hidden)),
 'incomingCount',(SELECT count(*) FROM moveclub_live_friend_requests WHERE recipient_id=p_actor AND status='pending')
 );
$$;


-- Source: 20261016073000_notification_unread_batch.sql sha256=b8e87a9c0482244da4f3227c98fe5cb98d5eeb1212a07e645d178f02a27731c5

-- Return remaining unread items on the next open when inbox exceeds a batch.
CREATE OR REPLACE FUNCTION public.moveclub_live_inbox(p_actor text) RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path=public,pg_temp AS $$
 SELECT jsonb_build_object(
 'chats',coalesce((SELECT jsonb_agg(x) FROM (
 SELECT 'dm:'||u.id AS scope,count(m.id) FILTER(WHERE m.id>coalesce(r.last_id,0) AND m.recipient_id=p_actor)::int AS unread,coalesce(max(m.id),0) AS ceiling
 FROM moveclub_live_friendships f JOIN moveclub_live_users u ON u.id=CASE WHEN f.user_low=p_actor THEN f.user_high ELSE f.user_low END AND u.status='active'
 LEFT JOIN moveclub_live_direct_messages m ON (m.sender_id=p_actor AND m.recipient_id=u.id) OR (m.sender_id=u.id AND m.recipient_id=p_actor)
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='dm:'||u.id
 WHERE p_actor IN(f.user_low,f.user_high) GROUP BY u.id,r.last_id
 UNION ALL
 SELECT 'circle:'||c.id,count(m.id) FILTER(WHERE m.id>greatest(coalesce(r.last_id,0),b.joined_message_id) AND m.user_id<>p_actor)::int,coalesce(max(m.id),0)
 FROM moveclub_live_memberships b JOIN moveclub_live_circles c ON c.id=b.circle_id
 LEFT JOIN moveclub_live_messages m ON m.circle_id=c.id AND NOT m.hidden AND m.id>b.joined_message_id
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='circle:'||c.id
 WHERE b.user_id=p_actor AND b.status='active' GROUP BY c.id,r.last_id,b.joined_message_id
 ) x),'[]'::jsonb),
 'notifications',coalesce((SELECT jsonb_agg(x ORDER BY x.id DESC) FROM (
 SELECT n.id,n.actor_id,n.circle_id,n.post_id,n.comment_id,n.kind,n.created,u.name,u.avatar,
 left(coalesce(cm.text,p.note,''),120) AS preview,r.notification_id IS NULL AS unread
 FROM moveclub_live_notifications n JOIN moveclub_live_users u ON u.id=n.actor_id
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN moveclub_live_posts p ON p.id=n.post_id
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND (n.comment_id IS NULL OR NOT cm.hidden)
 ORDER BY (r.notification_id IS NULL) DESC,n.id DESC LIMIT 100
 ) x),'[]'::jsonb),
 'interactionUnread',(SELECT count(*) FROM moveclub_live_notifications n
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND r.notification_id IS NULL AND (n.comment_id IS NULL OR NOT cm.hidden)),
 'incomingCount',(SELECT count(*) FROM moveclub_live_friend_requests WHERE recipient_id=p_actor AND status='pending')
 );
$$;


-- Source: 20261016080000_personal_workouts.sql sha256=3062b5dc1101ff547e0ba01fbda0691ec757c06ece85cabb01e4f2bfc487c7ae

-- Preserve records: owner hiding is reversible; deletion is a recoverable trash state.
ALTER TABLE public.moveclub_live_posts ADD COLUMN owner_hidden boolean NOT NULL DEFAULT false;
ALTER TABLE public.moveclub_live_posts ADD COLUMN deleted_at timestamptz;
CREATE INDEX moveclub_live_posts_owner_live ON public.moveclub_live_posts(user_id,id DESC) WHERE deleted_at IS NULL;
CREATE FUNCTION public.moveclub_live_publish_workout(p_actor text,p jsonb,p_circles text[]) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE cid text; post moveclub_live_posts; c moveclub_live_circles; m moveclub_live_memberships;
BEGIN
 PERFORM id FROM moveclub_live_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 IF cardinality(p_circles)>50 THEN RETURN jsonb_build_object('error','圈子数量过多','status',400);END IF;
 FOREACH cid IN ARRAY p_circles LOOP
  SELECT * INTO c FROM moveclub_live_circles WHERE id=cid FOR UPDATE;
  SELECT * INTO m FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=p_actor FOR UPDATE;
  IF c.id IS NULL OR m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','请选择仍已加入的圈子','status',403);END IF;
  IF c.status<>'active' THEN RETURN jsonb_build_object('error','所选圈子已冻结，请重新选择','status',409);END IF;
 END LOOP;
 IF NOT EXISTS(SELECT 1 FROM moveclub_live_photos WHERE id=p->>'photo' AND user_id=p_actor) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
 PERFORM set_config('fitness.post_scope','private',true);
 INSERT INTO moveclub_live_posts(user_id,kind,minutes,note,photo,day) VALUES(p_actor,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
 INSERT INTO moveclub_live_post_circles(circle_id,post_id) SELECT DISTINCT unnest(p_circles),post.id;
 RETURN jsonb_build_object('ok',true,'postId',post.id,'circleIds',to_jsonb(p_circles));
END $$;
CREATE FUNCTION public.moveclub_live_workout_action(p_actor text,p_id bigint,p_action text) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE post moveclub_live_posts;
BEGIN
 PERFORM id FROM moveclub_live_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 SELECT * INTO post FROM moveclub_live_posts WHERE id=p_id AND user_id=p_actor FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','只能管理自己的动态','status',404);END IF;
 IF p_action='delete' THEN UPDATE moveclub_live_posts SET deleted_at=coalesce(deleted_at,now()) WHERE id=p_id;
 ELSIF p_action='restore' THEN UPDATE moveclub_live_posts SET deleted_at=NULL WHERE id=p_id;
 ELSIF p_action='hide' AND post.deleted_at IS NULL THEN UPDATE moveclub_live_posts SET owner_hidden=true WHERE id=p_id;
 ELSIF p_action='show' AND post.deleted_at IS NULL THEN UPDATE moveclub_live_posts SET owner_hidden=false WHERE id=p_id;
 ELSE RETURN jsonb_build_object('error','动态状态或操作无效','status',409);END IF;
 RETURN jsonb_build_object('ok',true);
END $$;
REVOKE ALL ON FUNCTION public.moveclub_live_publish_workout(text,jsonb,text[]),public.moveclub_live_workout_action(text,bigint,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.moveclub_live_publish_workout(text,jsonb,text[]),public.moveclub_live_workout_action(text,bigint,text) TO service_role;

CREATE OR REPLACE FUNCTION public.moveclub_live_circle_action(p_actor text,p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u moveclub_live_users;c moveclub_live_circles;m moveclub_live_memberships;target moveclub_live_memberships;post moveclub_live_posts;reply moveclub_live_comments;cid text:=p->>'circle_id'; n integer;kind text;ident bigint;flag boolean;
BEGIN
 SELECT * INTO u FROM moveclub_live_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 IF p_action='private_post' THEN
  IF NOT EXISTS(SELECT 1 FROM moveclub_live_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
  PERFORM set_config('fitness.post_scope','private',true);
  INSERT INTO moveclub_live_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
  RETURN jsonb_build_object('ok',true,'post_id',post.id);
 ELSIF p_action='create' THEN
  IF (SELECT count(*) FROM moveclub_live_circles WHERE owner_id=u.id)>=5 OR (SELECT count(*) FROM moveclub_live_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达圈子内测数量上限','status',409);END IF;
  INSERT INTO moveclub_live_circles(id,name,description,owner_id,invite_code,discoverable)
   VALUES(cid,p->>'name',p->>'description',u.id,p->>'invite_code',(p->>'discoverable')::boolean);
  INSERT INTO moveclub_live_memberships(circle_id,user_id,role) VALUES(cid,u.id,'owner');
 ELSE
  IF p_action='join' AND coalesce(p->>'invite','')<>'' THEN
   SELECT * INTO c FROM moveclub_live_circles WHERE invite_code=lower(p->>'invite') FOR UPDATE;cid:=c.id;
  ELSE SELECT * INTO c FROM moveclub_live_circles WHERE id=cid FOR UPDATE;END IF;
  IF c.id IS NULL THEN RETURN jsonb_build_object('error','圈子不存在或邀请码无效','status',404);END IF;
  SELECT * INTO m FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=u.id;
  IF p_action='join' THEN
   IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，暂不能加入','status',409);END IF;
   IF coalesce(p->>'invite','')='' AND NOT c.discoverable THEN RETURN jsonb_build_object('error','私密圈子需要邀请码','status',403);END IF;
   IF m.status='removed' THEN RETURN jsonb_build_object('error','你已被移出此圈子，请联系群主恢复','status',403);END IF;
   IF m.status='active' THEN RETURN jsonb_build_object('ok',true,'circle_id',cid);END IF;
   IF (SELECT count(*) FROM moveclub_live_memberships WHERE circle_id=cid AND status='active')>=200 OR (SELECT count(*) FROM moveclub_live_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达内测人数或圈子数量上限','status',409);END IF;
   INSERT INTO moveclub_live_memberships(circle_id,user_id,joined_message_id) VALUES(cid,u.id,coalesce((SELECT max(id) FROM moveclub_live_messages WHERE circle_id=cid),0));
  ELSIF p_action='leave' THEN
   IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','你不在此圈子','status',403);END IF;
   IF c.owner_id=u.id THEN RETURN jsonb_build_object('error','群主不能直接退出自己创建的圈子','status',409);END IF;
   DELETE FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=u.id;
  ELSE
   IF p_action IN ('post','message','comment','like','share') THEN
    IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','请先加入此圈子','status',403);END IF;
    IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，当前只可浏览','status',409);END IF;
    IF p_action='post' THEN
     IF NOT EXISTS(SELECT 1 FROM moveclub_live_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
     PERFORM set_config('fitness.post_scope',cid,true);
     INSERT INTO moveclub_live_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
     INSERT INTO moveclub_live_post_circles(circle_id,post_id) VALUES(cid,post.id);
    ELSIF p_action='message' THEN
     INSERT INTO moveclub_live_messages(user_id,text,circle_id) VALUES(u.id,p->>'text',cid);
    ELSE
     ident:=(p->>'post_id')::bigint;
     IF p_action='share' THEN
      IF NOT EXISTS(SELECT 1 FROM moveclub_live_posts WHERE id=ident AND user_id=u.id AND NOT owner_hidden AND deleted_at IS NULL) THEN RETURN jsonb_build_object('error','只能分享自己的打卡','status',403);END IF;
      IF EXISTS(SELECT 1 FROM moveclub_live_post_circles WHERE circle_id=cid AND post_id=ident AND hidden) THEN RETURN jsonb_build_object('error','该内容已被管理隐藏','status',403);END IF;
      INSERT INTO moveclub_live_post_circles(circle_id,post_id) VALUES(cid,ident) ON CONFLICT DO NOTHING;
     ELSE
      IF NOT EXISTS(SELECT 1 FROM moveclub_live_post_circles pc JOIN moveclub_live_posts fp ON fp.id=pc.post_id WHERE pc.circle_id=cid AND pc.post_id=ident AND NOT pc.hidden AND NOT fp.owner_hidden AND fp.deleted_at IS NULL) THEN RETURN jsonb_build_object('error','打卡不在当前圈子或已隐藏','status',404);END IF;
      IF p_action='comment' THEN
       IF p->>'parent_id' IS NOT NULL AND NOT EXISTS(SELECT 1 FROM moveclub_live_comments WHERE id=(p->>'parent_id')::bigint AND post_id=ident AND circle_id=cid AND NOT hidden) THEN RETURN jsonb_build_object('error','回复的评论不存在或不在此圈子','status',404);END IF;
       INSERT INTO moveclub_live_comments(post_id,user_id,text,circle_id,parent_id) VALUES(ident,u.id,p->>'text',cid,(p->>'parent_id')::bigint) RETURNING * INTO reply;
       RETURN jsonb_build_object('ok',true,'comment',to_jsonb(reply));
      ELSE
       DELETE FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id;
       IF NOT FOUND THEN INSERT INTO moveclub_live_likes(post_id,user_id,circle_id) VALUES(ident,u.id,cid);END IF;
       RETURN jsonb_build_object('ok',true,'liked',EXISTS(SELECT 1 FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id),'likes',(SELECT count(*) FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident));
      END IF;
     END IF;
    END IF;
   ELSE
    IF c.owner_id IS DISTINCT FROM u.id AND u.role<>'admin' THEN RETURN jsonb_build_object('error','仅群主或平台管理员可管理此圈子','status',403);END IF;
    IF c.status<>'active' AND u.role<>'admin' THEN RETURN jsonb_build_object('error','圈子已冻结，请联系平台管理员','status',409);END IF;
    IF p_action='update' THEN
     UPDATE moveclub_live_circles SET name=p->>'name',description=p->>'description',discoverable=(p->>'discoverable')::boolean WHERE id=cid;
    ELSIF p_action='rotate' THEN UPDATE moveclub_live_circles SET invite_code=p->>'invite_code' WHERE id=cid;
    ELSIF p_action='status' THEN
     IF u.role<>'admin' OR p->>'status' NOT IN ('active','frozen') THEN RETURN jsonb_build_object('error','无平台管理权限','status',403);END IF;
     UPDATE moveclub_live_circles SET status=p->>'status' WHERE id=cid;
    ELSIF p_action='member' THEN
     SELECT * INTO target FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=p->>'user_id';
     IF target.user_id IS NULL OR target.user_id=c.owner_id OR target.role='owner' OR p->>'status' NOT IN ('active','removed') THEN RETURN jsonb_build_object('error','成员或状态无效，不能移除群主','status',400);END IF;
     IF p->>'status'='active' AND (SELECT count(*) FROM moveclub_live_memberships WHERE circle_id=cid AND status='active')>=200 THEN RETURN jsonb_build_object('error','圈子人数已达内测上限','status',409);END IF;
     UPDATE moveclub_live_memberships SET status=p->>'status',joined_message_id=CASE WHEN p->>'status'='active' AND target.status='removed' THEN coalesce((SELECT max(id) FROM moveclub_live_messages WHERE circle_id=cid),0) ELSE joined_message_id END WHERE circle_id=cid AND user_id=target.user_id;
    ELSIF p_action='moderate' THEN
     kind:=p->>'kind';ident:=(p->>'id')::bigint;flag:=(p->>'hidden')::boolean;
     IF kind='posts' THEN UPDATE moveclub_live_post_circles SET hidden=flag WHERE circle_id=cid AND post_id=ident;
     ELSIF kind='messages' THEN UPDATE moveclub_live_messages SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSIF kind='comments' THEN UPDATE moveclub_live_comments SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSE RETURN jsonb_build_object('error','内容类型无效','status',400);END IF;
     GET DIAGNOSTICS n=ROW_COUNT;
     IF n=0 THEN RETURN jsonb_build_object('error','内容不在此圈子','status',404);END IF;
    ELSE RAISE EXCEPTION 'unsupported circle action';END IF;
   END IF;
  END IF;
 END IF;
 IF p_action NOT IN ('post','message','comment','like','share') THEN
  INSERT INTO moveclub_live_audit(actor_id,action,target_id,created) VALUES(u.id,'circle.'||p_action,cid,extract(epoch from now())::bigint);
 END IF;
 RETURN jsonb_build_object('ok',true,'circle_id',cid);
END $$;

-- Return remaining unread items on the next open when inbox exceeds a batch.
CREATE OR REPLACE FUNCTION public.moveclub_live_inbox(p_actor text) RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path=public,pg_temp AS $$
 SELECT jsonb_build_object(
 'chats',coalesce((SELECT jsonb_agg(x) FROM (
 SELECT 'dm:'||u.id AS scope,count(m.id) FILTER(WHERE m.id>coalesce(r.last_id,0) AND m.recipient_id=p_actor)::int AS unread,coalesce(max(m.id),0) AS ceiling
 FROM moveclub_live_friendships f JOIN moveclub_live_users u ON u.id=CASE WHEN f.user_low=p_actor THEN f.user_high ELSE f.user_low END AND u.status='active'
 LEFT JOIN moveclub_live_direct_messages m ON (m.sender_id=p_actor AND m.recipient_id=u.id) OR (m.sender_id=u.id AND m.recipient_id=p_actor)
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='dm:'||u.id
 WHERE p_actor IN(f.user_low,f.user_high) GROUP BY u.id,r.last_id
 UNION ALL
 SELECT 'circle:'||c.id,count(m.id) FILTER(WHERE m.id>greatest(coalesce(r.last_id,0),b.joined_message_id) AND m.user_id<>p_actor)::int,coalesce(max(m.id),0)
 FROM moveclub_live_memberships b JOIN moveclub_live_circles c ON c.id=b.circle_id
 LEFT JOIN moveclub_live_messages m ON m.circle_id=c.id AND NOT m.hidden AND m.id>b.joined_message_id
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='circle:'||c.id
 WHERE b.user_id=p_actor AND b.status='active' GROUP BY c.id,r.last_id,b.joined_message_id
 ) x),'[]'::jsonb),
 'notifications',coalesce((SELECT jsonb_agg(x ORDER BY x.id DESC) FROM (
 SELECT n.id,n.actor_id,n.circle_id,n.post_id,n.comment_id,n.kind,n.created,u.name,u.avatar,
 left(coalesce(cm.text,p.note,''),120) AS preview,r.notification_id IS NULL AS unread
 FROM moveclub_live_notifications n JOIN moveclub_live_users u ON u.id=n.actor_id
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN moveclub_live_posts p ON p.id=n.post_id AND NOT p.owner_hidden AND p.deleted_at IS NULL
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND (n.comment_id IS NULL OR NOT cm.hidden)
 ORDER BY (r.notification_id IS NULL) DESC,n.id DESC LIMIT 100
 ) x),'[]'::jsonb),
 'interactionUnread',(SELECT count(*) FROM moveclub_live_notifications n
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN moveclub_live_posts fp ON fp.id=n.post_id AND NOT fp.owner_hidden AND fp.deleted_at IS NULL
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND r.notification_id IS NULL AND (n.comment_id IS NULL OR NOT cm.hidden)),
 'incomingCount',(SELECT count(*) FROM moveclub_live_friend_requests WHERE recipient_id=p_actor AND status='pending')
 );
$$;


-- Source: 20261016090000_workout_details_withdraw.sql sha256=1581bd082c4bfb91dfaf8ea97fb04bcdb3953d8405479dafd6eb44d349f50d3e

ALTER TABLE public.moveclub_live_comments ADD COLUMN withdrawn_at timestamptz;
CREATE FUNCTION public.moveclub_live_withdraw_comment(p_actor text,p_id bigint) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
BEGIN
 PERFORM id FROM moveclub_live_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401); END IF;
 UPDATE moveclub_live_comments SET withdrawn_at=coalesce(withdrawn_at,now()) WHERE id=p_id AND user_id=p_actor;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','只能撤销自己的评论或回复','status',404);END IF;
 RETURN jsonb_build_object('ok',true);
END $$;
REVOKE ALL ON FUNCTION public.moveclub_live_withdraw_comment(text,bigint) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.moveclub_live_withdraw_comment(text,bigint) TO service_role;

CREATE OR REPLACE FUNCTION public.moveclub_live_circle_action(p_actor text,p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u moveclub_live_users;c moveclub_live_circles;m moveclub_live_memberships;target moveclub_live_memberships;post moveclub_live_posts;reply moveclub_live_comments;cid text:=p->>'circle_id'; n integer;kind text;ident bigint;flag boolean;
BEGIN
 SELECT * INTO u FROM moveclub_live_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 IF p_action='private_post' THEN
  IF NOT EXISTS(SELECT 1 FROM moveclub_live_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
  PERFORM set_config('fitness.post_scope','private',true);
  INSERT INTO moveclub_live_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
  RETURN jsonb_build_object('ok',true,'post_id',post.id);
 ELSIF p_action='create' THEN
  IF (SELECT count(*) FROM moveclub_live_circles WHERE owner_id=u.id)>=5 OR (SELECT count(*) FROM moveclub_live_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达圈子内测数量上限','status',409);END IF;
  INSERT INTO moveclub_live_circles(id,name,description,owner_id,invite_code,discoverable)
   VALUES(cid,p->>'name',p->>'description',u.id,p->>'invite_code',(p->>'discoverable')::boolean);
  INSERT INTO moveclub_live_memberships(circle_id,user_id,role) VALUES(cid,u.id,'owner');
 ELSE
  IF p_action='join' AND coalesce(p->>'invite','')<>'' THEN
   SELECT * INTO c FROM moveclub_live_circles WHERE invite_code=lower(p->>'invite') FOR UPDATE;cid:=c.id;
  ELSE SELECT * INTO c FROM moveclub_live_circles WHERE id=cid FOR UPDATE;END IF;
  IF c.id IS NULL THEN RETURN jsonb_build_object('error','圈子不存在或邀请码无效','status',404);END IF;
  SELECT * INTO m FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=u.id;
  IF p_action='join' THEN
   IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，暂不能加入','status',409);END IF;
   IF coalesce(p->>'invite','')='' AND NOT c.discoverable THEN RETURN jsonb_build_object('error','私密圈子需要邀请码','status',403);END IF;
   IF m.status='removed' THEN RETURN jsonb_build_object('error','你已被移出此圈子，请联系群主恢复','status',403);END IF;
   IF m.status='active' THEN RETURN jsonb_build_object('ok',true,'circle_id',cid);END IF;
   IF (SELECT count(*) FROM moveclub_live_memberships WHERE circle_id=cid AND status='active')>=200 OR (SELECT count(*) FROM moveclub_live_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达内测人数或圈子数量上限','status',409);END IF;
   INSERT INTO moveclub_live_memberships(circle_id,user_id,joined_message_id) VALUES(cid,u.id,coalesce((SELECT max(id) FROM moveclub_live_messages WHERE circle_id=cid),0));
  ELSIF p_action='leave' THEN
   IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','你不在此圈子','status',403);END IF;
   IF c.owner_id=u.id THEN RETURN jsonb_build_object('error','群主不能直接退出自己创建的圈子','status',409);END IF;
   DELETE FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=u.id;
  ELSE
   IF p_action IN ('post','message','comment','like','share') THEN
    IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','请先加入此圈子','status',403);END IF;
    IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，当前只可浏览','status',409);END IF;
    IF p_action='post' THEN
     IF NOT EXISTS(SELECT 1 FROM moveclub_live_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
     PERFORM set_config('fitness.post_scope',cid,true);
     INSERT INTO moveclub_live_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
     INSERT INTO moveclub_live_post_circles(circle_id,post_id) VALUES(cid,post.id);
    ELSIF p_action='message' THEN
     INSERT INTO moveclub_live_messages(user_id,text,circle_id) VALUES(u.id,p->>'text',cid);
    ELSE
     ident:=(p->>'post_id')::bigint;
     IF p_action='share' THEN
      IF NOT EXISTS(SELECT 1 FROM moveclub_live_posts WHERE id=ident AND user_id=u.id AND NOT owner_hidden AND deleted_at IS NULL) THEN RETURN jsonb_build_object('error','只能分享自己的打卡','status',403);END IF;
      IF EXISTS(SELECT 1 FROM moveclub_live_post_circles WHERE circle_id=cid AND post_id=ident AND hidden) THEN RETURN jsonb_build_object('error','该内容已被管理隐藏','status',403);END IF;
      INSERT INTO moveclub_live_post_circles(circle_id,post_id) VALUES(cid,ident) ON CONFLICT DO NOTHING;
     ELSE
      IF NOT EXISTS(SELECT 1 FROM moveclub_live_post_circles pc JOIN moveclub_live_posts fp ON fp.id=pc.post_id WHERE pc.circle_id=cid AND pc.post_id=ident AND NOT pc.hidden AND NOT fp.owner_hidden AND fp.deleted_at IS NULL) THEN RETURN jsonb_build_object('error','打卡不在当前圈子或已隐藏','status',404);END IF;
      IF p_action='comment' THEN
       IF p->>'parent_id' IS NOT NULL AND NOT EXISTS(SELECT 1 FROM moveclub_live_comments WHERE id=(p->>'parent_id')::bigint AND post_id=ident AND circle_id=cid AND NOT hidden AND withdrawn_at IS NULL) THEN RETURN jsonb_build_object('error','回复的评论不存在或不在此圈子','status',404);END IF;
       INSERT INTO moveclub_live_comments(post_id,user_id,text,circle_id,parent_id) VALUES(ident,u.id,p->>'text',cid,(p->>'parent_id')::bigint) RETURNING * INTO reply;
       RETURN jsonb_build_object('ok',true,'comment',to_jsonb(reply));
      ELSE
       DELETE FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id;
       IF NOT FOUND THEN INSERT INTO moveclub_live_likes(post_id,user_id,circle_id) VALUES(ident,u.id,cid);END IF;
       RETURN jsonb_build_object('ok',true,'liked',EXISTS(SELECT 1 FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id),'likes',(SELECT count(*) FROM moveclub_live_likes WHERE circle_id=cid AND post_id=ident));
      END IF;
     END IF;
    END IF;
   ELSE
    IF c.owner_id IS DISTINCT FROM u.id AND u.role<>'admin' THEN RETURN jsonb_build_object('error','仅群主或平台管理员可管理此圈子','status',403);END IF;
    IF c.status<>'active' AND u.role<>'admin' THEN RETURN jsonb_build_object('error','圈子已冻结，请联系平台管理员','status',409);END IF;
    IF p_action='update' THEN
     UPDATE moveclub_live_circles SET name=p->>'name',description=p->>'description',discoverable=(p->>'discoverable')::boolean WHERE id=cid;
    ELSIF p_action='rotate' THEN UPDATE moveclub_live_circles SET invite_code=p->>'invite_code' WHERE id=cid;
    ELSIF p_action='status' THEN
     IF u.role<>'admin' OR p->>'status' NOT IN ('active','frozen') THEN RETURN jsonb_build_object('error','无平台管理权限','status',403);END IF;
     UPDATE moveclub_live_circles SET status=p->>'status' WHERE id=cid;
    ELSIF p_action='member' THEN
     SELECT * INTO target FROM moveclub_live_memberships WHERE circle_id=cid AND user_id=p->>'user_id';
     IF target.user_id IS NULL OR target.user_id=c.owner_id OR target.role='owner' OR p->>'status' NOT IN ('active','removed') THEN RETURN jsonb_build_object('error','成员或状态无效，不能移除群主','status',400);END IF;
     IF p->>'status'='active' AND (SELECT count(*) FROM moveclub_live_memberships WHERE circle_id=cid AND status='active')>=200 THEN RETURN jsonb_build_object('error','圈子人数已达内测上限','status',409);END IF;
     UPDATE moveclub_live_memberships SET status=p->>'status',joined_message_id=CASE WHEN p->>'status'='active' AND target.status='removed' THEN coalesce((SELECT max(id) FROM moveclub_live_messages WHERE circle_id=cid),0) ELSE joined_message_id END WHERE circle_id=cid AND user_id=target.user_id;
    ELSIF p_action='moderate' THEN
     kind:=p->>'kind';ident:=(p->>'id')::bigint;flag:=(p->>'hidden')::boolean;
     IF kind='posts' THEN UPDATE moveclub_live_post_circles SET hidden=flag WHERE circle_id=cid AND post_id=ident;
     ELSIF kind='messages' THEN UPDATE moveclub_live_messages SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSIF kind='comments' THEN UPDATE moveclub_live_comments SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSE RETURN jsonb_build_object('error','内容类型无效','status',400);END IF;
     GET DIAGNOSTICS n=ROW_COUNT;
     IF n=0 THEN RETURN jsonb_build_object('error','内容不在此圈子','status',404);END IF;
    ELSE RAISE EXCEPTION 'unsupported circle action';END IF;
   END IF;
  END IF;
 END IF;
 IF p_action NOT IN ('post','message','comment','like','share') THEN
  INSERT INTO moveclub_live_audit(actor_id,action,target_id,created) VALUES(u.id,'circle.'||p_action,cid,extract(epoch from now())::bigint);
 END IF;
 RETURN jsonb_build_object('ok',true,'circle_id',cid);
END $$;


-- Return remaining unread items on the next open when inbox exceeds a batch.
CREATE OR REPLACE FUNCTION public.moveclub_live_inbox(p_actor text) RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path=public,pg_temp AS $$
 SELECT jsonb_build_object(
 'chats',coalesce((SELECT jsonb_agg(x) FROM (
 SELECT 'dm:'||u.id AS scope,count(m.id) FILTER(WHERE m.id>coalesce(r.last_id,0) AND m.recipient_id=p_actor)::int AS unread,coalesce(max(m.id),0) AS ceiling
 FROM moveclub_live_friendships f JOIN moveclub_live_users u ON u.id=CASE WHEN f.user_low=p_actor THEN f.user_high ELSE f.user_low END AND u.status='active'
 LEFT JOIN moveclub_live_direct_messages m ON (m.sender_id=p_actor AND m.recipient_id=u.id) OR (m.sender_id=u.id AND m.recipient_id=p_actor)
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='dm:'||u.id
 WHERE p_actor IN(f.user_low,f.user_high) GROUP BY u.id,r.last_id
 UNION ALL
 SELECT 'circle:'||c.id,count(m.id) FILTER(WHERE m.id>greatest(coalesce(r.last_id,0),b.joined_message_id) AND m.user_id<>p_actor)::int,coalesce(max(m.id),0)
 FROM moveclub_live_memberships b JOIN moveclub_live_circles c ON c.id=b.circle_id
 LEFT JOIN moveclub_live_messages m ON m.circle_id=c.id AND NOT m.hidden AND m.id>b.joined_message_id
 LEFT JOIN moveclub_live_read_cursors r ON r.user_id=p_actor AND r.scope='circle:'||c.id
 WHERE b.user_id=p_actor AND b.status='active' GROUP BY c.id,r.last_id,b.joined_message_id
 ) x),'[]'::jsonb),
 'notifications',coalesce((SELECT jsonb_agg(x ORDER BY x.id DESC) FROM (
 SELECT n.id,n.actor_id,n.circle_id,n.post_id,n.comment_id,n.kind,n.created,u.name,u.avatar,
 left(coalesce(cm.text,p.note,''),120) AS preview,r.notification_id IS NULL AS unread
 FROM moveclub_live_notifications n JOIN moveclub_live_users u ON u.id=n.actor_id
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN moveclub_live_posts p ON p.id=n.post_id AND NOT p.owner_hidden AND p.deleted_at IS NULL
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND (n.comment_id IS NULL OR (NOT cm.hidden AND cm.withdrawn_at IS NULL))
 ORDER BY (r.notification_id IS NULL) DESC,n.id DESC LIMIT 100
 ) x),'[]'::jsonb),
 'interactionUnread',(SELECT count(*) FROM moveclub_live_notifications n
 JOIN moveclub_live_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN moveclub_live_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN moveclub_live_posts fp ON fp.id=n.post_id AND NOT fp.owner_hidden AND fp.deleted_at IS NULL
 LEFT JOIN moveclub_live_comments cm ON cm.id=n.comment_id
 LEFT JOIN moveclub_live_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND r.notification_id IS NULL AND (n.comment_id IS NULL OR (NOT cm.hidden AND cm.withdrawn_at IS NULL))),
 'incomingCount',(SELECT count(*) FROM moveclub_live_friend_requests WHERE recipient_id=p_actor AND status='pending')
 );
$$;


-- Source: 20261019040000_wechat_identity.sql sha256=c0c0e95f1a702424a9f4673afc4c62bc9389bbed392b43978270a28daab267eb

-- Verified app-scoped identities; no nickname/phone-based automatic merging.
CREATE TABLE public.moveclub_live_wechat_identities (
 appid text NOT NULL, openid text NOT NULL,
 user_id text NOT NULL REFERENCES public.moveclub_live_users(id),
 created bigint NOT NULL,
 PRIMARY KEY(appid,openid), UNIQUE(appid,user_id)
);
CREATE TABLE public.moveclub_live_wechat_codes (
 code_hash text PRIMARY KEY, created bigint NOT NULL
);
ALTER TABLE public.moveclub_live_wechat_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.moveclub_live_wechat_codes ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.moveclub_live_wechat_identities,public.moveclub_live_wechat_codes FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON public.moveclub_live_wechat_identities,public.moveclub_live_wechat_codes TO service_role;
CREATE FUNCTION public.moveclub_live_wechat_login(p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u moveclub_live_users; ident moveclub_live_wechat_identities; stamp bigint:=extract(epoch from now())::bigint; uid text;
BEGIN
 -- One app-scoped identity and one account binding are serialized across requests.
 PERFORM pg_advisory_xact_lock(hashtextextended('wechat:'||(p->>'appid')||':'||(p->>'openid'),0));
 IF coalesce(p->>'bind_user','')<>'' THEN
  SELECT * INTO u FROM moveclub_live_users WHERE id=p->>'bind_user' FOR UPDATE;
  IF NOT FOUND OR u.status<>'active' THEN RETURN jsonb_build_object('status',401,'error','请重新登录后绑定'); END IF;
  -- A sign-out or recovery between HTTP validation and this transaction cancels binding.
  IF NOT EXISTS(SELECT 1 FROM moveclub_live_sessions WHERE token_hash=p->>'existing_token_hash' AND user_id=u.id AND expires>stamp) THEN
   RETURN jsonb_build_object('status',401,'error','请重新登录后绑定'); END IF;
 END IF;
 DELETE FROM moveclub_live_wechat_codes WHERE created<stamp-86400;
 INSERT INTO moveclub_live_wechat_codes VALUES(p->>'code_hash',stamp) ON CONFLICT DO NOTHING;
 IF NOT FOUND THEN RETURN jsonb_build_object('status',409,'error','登录凭证已使用，请重新点击'); END IF;
 SELECT * INTO ident FROM moveclub_live_wechat_identities WHERE appid=p->>'appid' AND openid=p->>'openid';
 IF coalesce(p->>'bind_user','')<>'' THEN
  IF ident.user_id IS NOT NULL AND ident.user_id<>u.id THEN
   RETURN jsonb_build_object('status',409,'error','此微信已关联其他账号，无法自动合并'); END IF;
  IF EXISTS(SELECT 1 FROM moveclub_live_wechat_identities WHERE appid=p->>'appid' AND user_id=u.id AND openid<>p->>'openid') THEN
   RETURN jsonb_build_object('status',409,'error','当前账号已绑定其他微信'); END IF;
  IF ident.user_id IS NULL THEN
   INSERT INTO moveclub_live_wechat_identities VALUES(p->>'appid',p->>'openid',u.id,stamp);
  END IF;
  INSERT INTO moveclub_live_audit(actor_id,action,target_id,created) VALUES(u.id,'account.wechat.bind',u.id,stamp);
 ELSE
  IF ident.user_id IS NULL THEN
   INSERT INTO moveclub_live_users(id,name,username,password_hash,recovery_hash,created_at)
    VALUES(p->>'id','运动搭子',p->>'username',p->>'password_hash',p->>'recovery_hash',stamp) RETURNING * INTO u;
   INSERT INTO moveclub_live_wechat_identities VALUES(p->>'appid',p->>'openid',u.id,stamp);
  ELSE
   SELECT * INTO u FROM moveclub_live_users WHERE id=ident.user_id FOR UPDATE;
   IF NOT FOUND OR u.status<>'active' THEN RETURN jsonb_build_object('status',403,'error','账号暂不可用'); END IF;
  END IF;
  INSERT INTO moveclub_live_sessions(token_hash,user_id,created,expires,client)
   VALUES(p->>'token_hash',u.id,stamp,stamp+604800,'mini');
  INSERT INTO moveclub_live_audit(actor_id,action,target_id,created) VALUES(u.id,'account.wechat.login',u.id,stamp);
 END IF;
 RETURN jsonb_build_object('user_id',u.id);
END $$;
REVOKE ALL ON FUNCTION public.moveclub_live_wechat_login(jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.moveclub_live_wechat_login(jsonb) TO service_role;


-- Remove only the migration seed in the NEW, empty namespace.
DELETE FROM public.moveclub_live_circles WHERE id='legacy-friends' AND NOT EXISTS(SELECT 1 FROM public.moveclub_live_users);

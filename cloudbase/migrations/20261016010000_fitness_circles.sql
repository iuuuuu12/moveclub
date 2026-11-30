CREATE TABLE public.fitness_circles (
 id text PRIMARY KEY, name text NOT NULL CHECK(char_length(name) BETWEEN 1 AND 24),
 description text NOT NULL DEFAULT '' CHECK(char_length(description)<=120),
 owner_id text REFERENCES public.fitness_users(id), invite_code text UNIQUE NOT NULL,
 discoverable boolean NOT NULL DEFAULT true,
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','frozen')),
 created bigint NOT NULL DEFAULT extract(epoch from now())::bigint
);
CREATE TABLE public.fitness_memberships (
 circle_id text NOT NULL REFERENCES public.fitness_circles(id), user_id text NOT NULL REFERENCES public.fitness_users(id),
 role text NOT NULL DEFAULT 'member' CHECK(role IN ('owner','member')),
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','removed')),
 joined_at bigint NOT NULL DEFAULT extract(epoch from now())::bigint, joined_message_id bigint NOT NULL DEFAULT 0,
 PRIMARY KEY(circle_id,user_id)
);
CREATE INDEX fitness_memberships_user ON public.fitness_memberships(user_id,status);
CREATE TABLE public.fitness_post_circles (
 circle_id text NOT NULL REFERENCES public.fitness_circles(id), post_id bigint NOT NULL REFERENCES public.fitness_posts(id),
 hidden boolean NOT NULL DEFAULT false, shared_at bigint NOT NULL DEFAULT extract(epoch from now())::bigint,
 PRIMARY KEY(circle_id,post_id)
);
CREATE INDEX fitness_post_circles_post ON public.fitness_post_circles(post_id);
INSERT INTO public.fitness_circles(id,name,description,owner_id,invite_code)
 VALUES('legacy-friends','MOVE CLUB 体验圈','一起练，从今天的一小步开始。',
 (SELECT id FROM public.fitness_users WHERE username='huohuo'),'friends1');
INSERT INTO public.fitness_memberships(circle_id,user_id,role,joined_at)
 SELECT 'legacy-friends',id,CASE WHEN username='huohuo' THEN 'owner' ELSE 'member' END,0 FROM public.fitness_users;
INSERT INTO public.fitness_post_circles(circle_id,post_id) SELECT 'legacy-friends',id FROM public.fitness_posts;
ALTER TABLE public.fitness_messages ADD COLUMN circle_id text REFERENCES public.fitness_circles(id);
UPDATE public.fitness_messages SET circle_id='legacy-friends';
ALTER TABLE public.fitness_messages ALTER COLUMN circle_id SET NOT NULL;
ALTER TABLE public.fitness_messages ADD COLUMN hidden boolean NOT NULL DEFAULT false;
CREATE INDEX fitness_messages_circle ON public.fitness_messages(circle_id,id DESC);
ALTER TABLE public.fitness_comments ADD COLUMN circle_id text REFERENCES public.fitness_circles(id);
UPDATE public.fitness_comments SET circle_id='legacy-friends';
ALTER TABLE public.fitness_comments ALTER COLUMN circle_id SET NOT NULL;
ALTER TABLE public.fitness_comments ADD COLUMN hidden boolean NOT NULL DEFAULT false;
CREATE INDEX fitness_comments_circle ON public.fitness_comments(circle_id,post_id,id);
ALTER TABLE public.fitness_likes ADD COLUMN circle_id text REFERENCES public.fitness_circles(id);
UPDATE public.fitness_likes SET circle_id='legacy-friends';
ALTER TABLE public.fitness_likes ALTER COLUMN circle_id SET NOT NULL;
ALTER TABLE public.fitness_likes DROP CONSTRAINT fitness_likes_pkey;
ALTER TABLE public.fitness_likes ADD PRIMARY KEY(post_id,user_id,circle_id);
DO $$ DECLARE t text;BEGIN
 FOREACH t IN ARRAY ARRAY['fitness_circles','fitness_memberships','fitness_post_circles'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,anon,authenticated',t);
  EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON TABLE public.%I TO service_role',t);
 END LOOP;
END $$;
-- Leave prior binary-compatible account RPC available; new registration is atomic with membership.
CREATE FUNCTION public.fitness_register_circle(p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE cid text;result jsonb;
BEGIN
 IF coalesce(p->>'circle_invite','')<>'' THEN
  SELECT id INTO cid FROM fitness_circles WHERE invite_code=lower(p->>'circle_invite') AND status='active' FOR UPDATE;
  IF NOT FOUND THEN RETURN jsonb_build_object('error','圈子邀请码无效或圈子已冻结','status',400);END IF;
  IF (SELECT count(*) FROM fitness_memberships WHERE circle_id=cid AND status='active')>=200 THEN RETURN jsonb_build_object('error','圈子人数已达内测上限','status',409);END IF;
 END IF;
 result:=fitness_account_action('register',p);
 IF result ? 'error' THEN RETURN result;END IF;
 IF cid IS NOT NULL THEN INSERT INTO fitness_memberships(circle_id,user_id,joined_message_id) VALUES(cid,p->>'id',coalesce((SELECT max(id) FROM fitness_messages WHERE circle_id=cid),0));END IF;
 RETURN result;
END $$;
CREATE FUNCTION public.fitness_circle_action(p_actor text,p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u fitness_users;c fitness_circles;m fitness_memberships;target fitness_memberships;post fitness_posts;cid text:=p->>'circle_id'; n integer;kind text;ident bigint;flag boolean;
BEGIN
 SELECT * INTO u FROM fitness_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 IF p_action='private_post' THEN
  IF NOT EXISTS(SELECT 1 FROM fitness_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
  PERFORM set_config('fitness.post_scope','private',true);
  INSERT INTO fitness_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
  RETURN jsonb_build_object('ok',true,'post_id',post.id);
 ELSIF p_action='create' THEN
  IF (SELECT count(*) FROM fitness_circles WHERE owner_id=u.id)>=5 OR (SELECT count(*) FROM fitness_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达圈子内测数量上限','status',409);END IF;
  INSERT INTO fitness_circles(id,name,description,owner_id,invite_code,discoverable)
   VALUES(cid,p->>'name',p->>'description',u.id,p->>'invite_code',(p->>'discoverable')::boolean);
  INSERT INTO fitness_memberships(circle_id,user_id,role) VALUES(cid,u.id,'owner');
 ELSE
  IF p_action='join' AND coalesce(p->>'invite','')<>'' THEN
   SELECT * INTO c FROM fitness_circles WHERE invite_code=lower(p->>'invite') FOR UPDATE;cid:=c.id;
  ELSE SELECT * INTO c FROM fitness_circles WHERE id=cid FOR UPDATE;END IF;
  IF c.id IS NULL THEN RETURN jsonb_build_object('error','圈子不存在或邀请码无效','status',404);END IF;
  SELECT * INTO m FROM fitness_memberships WHERE circle_id=cid AND user_id=u.id;
  IF p_action='join' THEN
   IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，暂不能加入','status',409);END IF;
   IF coalesce(p->>'invite','')='' AND NOT c.discoverable THEN RETURN jsonb_build_object('error','私密圈子需要邀请码','status',403);END IF;
   IF m.status='removed' THEN RETURN jsonb_build_object('error','你已被移出此圈子，请联系群主恢复','status',403);END IF;
   IF m.status='active' THEN RETURN jsonb_build_object('ok',true,'circle_id',cid);END IF;
   IF (SELECT count(*) FROM fitness_memberships WHERE circle_id=cid AND status='active')>=200 OR (SELECT count(*) FROM fitness_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达内测人数或圈子数量上限','status',409);END IF;
   INSERT INTO fitness_memberships(circle_id,user_id,joined_message_id) VALUES(cid,u.id,coalesce((SELECT max(id) FROM fitness_messages WHERE circle_id=cid),0));
  ELSIF p_action='leave' THEN
   IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','你不在此圈子','status',403);END IF;
   IF c.owner_id=u.id THEN RETURN jsonb_build_object('error','群主不能直接退出自己创建的圈子','status',409);END IF;
   DELETE FROM fitness_memberships WHERE circle_id=cid AND user_id=u.id;
  ELSE
   IF p_action IN ('post','message','comment','like','share') THEN
    IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','请先加入此圈子','status',403);END IF;
    IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，当前只可浏览','status',409);END IF;
    IF p_action='post' THEN
     IF NOT EXISTS(SELECT 1 FROM fitness_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
     PERFORM set_config('fitness.post_scope',cid,true);
     INSERT INTO fitness_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
     INSERT INTO fitness_post_circles(circle_id,post_id) VALUES(cid,post.id);
    ELSIF p_action='message' THEN
     INSERT INTO fitness_messages(user_id,text,circle_id) VALUES(u.id,p->>'text',cid);
    ELSE
     ident:=(p->>'post_id')::bigint;
     IF p_action='share' THEN
      IF NOT EXISTS(SELECT 1 FROM fitness_posts WHERE id=ident AND user_id=u.id) THEN RETURN jsonb_build_object('error','只能分享自己的打卡','status',403);END IF;
      IF EXISTS(SELECT 1 FROM fitness_post_circles WHERE circle_id=cid AND post_id=ident AND hidden) THEN RETURN jsonb_build_object('error','该内容已被管理隐藏','status',403);END IF;
      INSERT INTO fitness_post_circles(circle_id,post_id) VALUES(cid,ident) ON CONFLICT DO NOTHING;
     ELSE
      IF NOT EXISTS(SELECT 1 FROM fitness_post_circles WHERE circle_id=cid AND post_id=ident AND NOT hidden) THEN RETURN jsonb_build_object('error','打卡不在当前圈子或已隐藏','status',404);END IF;
      IF p_action='comment' THEN INSERT INTO fitness_comments(post_id,user_id,text,circle_id) VALUES(ident,u.id,p->>'text',cid);
      ELSE
       DELETE FROM fitness_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id;
       IF NOT FOUND THEN INSERT INTO fitness_likes(post_id,user_id,circle_id) VALUES(ident,u.id,cid);END IF;
      END IF;
     END IF;
    END IF;
   ELSE
    IF c.owner_id IS DISTINCT FROM u.id AND u.role<>'admin' THEN RETURN jsonb_build_object('error','仅群主或平台管理员可管理此圈子','status',403);END IF;
    IF c.status<>'active' AND u.role<>'admin' THEN RETURN jsonb_build_object('error','圈子已冻结，请联系平台管理员','status',409);END IF;
    IF p_action='update' THEN
     UPDATE fitness_circles SET name=p->>'name',description=p->>'description',discoverable=(p->>'discoverable')::boolean WHERE id=cid;
    ELSIF p_action='rotate' THEN UPDATE fitness_circles SET invite_code=p->>'invite_code' WHERE id=cid;
    ELSIF p_action='status' THEN
     IF u.role<>'admin' OR p->>'status' NOT IN ('active','frozen') THEN RETURN jsonb_build_object('error','无平台管理权限','status',403);END IF;
     UPDATE fitness_circles SET status=p->>'status' WHERE id=cid;
    ELSIF p_action='member' THEN
     SELECT * INTO target FROM fitness_memberships WHERE circle_id=cid AND user_id=p->>'user_id';
     IF target.user_id IS NULL OR target.user_id=c.owner_id OR target.role='owner' OR p->>'status' NOT IN ('active','removed') THEN RETURN jsonb_build_object('error','成员或状态无效，不能移除群主','status',400);END IF;
     IF p->>'status'='active' AND (SELECT count(*) FROM fitness_memberships WHERE circle_id=cid AND status='active')>=200 THEN RETURN jsonb_build_object('error','圈子人数已达内测上限','status',409);END IF;
     UPDATE fitness_memberships SET status=p->>'status',joined_message_id=CASE WHEN p->>'status'='active' AND target.status='removed' THEN coalesce((SELECT max(id) FROM fitness_messages WHERE circle_id=cid),0) ELSE joined_message_id END WHERE circle_id=cid AND user_id=target.user_id;
    ELSIF p_action='moderate' THEN
     kind:=p->>'kind';ident:=(p->>'id')::bigint;flag:=(p->>'hidden')::boolean;
     IF kind='posts' THEN UPDATE fitness_post_circles SET hidden=flag WHERE circle_id=cid AND post_id=ident;
     ELSIF kind='messages' THEN UPDATE fitness_messages SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSIF kind='comments' THEN UPDATE fitness_comments SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSE RETURN jsonb_build_object('error','内容类型无效','status',400);END IF;
     GET DIAGNOSTICS n=ROW_COUNT;
     IF n=0 THEN RETURN jsonb_build_object('error','内容不在此圈子','status',404);END IF;
    ELSE RAISE EXCEPTION 'unsupported circle action';END IF;
   END IF;
  END IF;
 END IF;
 IF p_action NOT IN ('post','message','comment','like','share') THEN
  INSERT INTO fitness_audit(actor_id,action,target_id,created) VALUES(u.id,'circle.'||p_action,cid,extract(epoch from now())::bigint);
 END IF;
 RETURN jsonb_build_object('ok',true,'circle_id',cid);
END $$;
REVOKE ALL ON FUNCTION public.fitness_register_circle(jsonb),public.fitness_circle_action(text,text,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.fitness_register_circle(jsonb),public.fitness_circle_action(text,text,jsonb) TO service_role;
-- Rolling-deploy compatibility for the prior single-circle service.
ALTER TABLE public.fitness_messages ALTER COLUMN circle_id SET DEFAULT 'legacy-friends';
ALTER TABLE public.fitness_comments ALTER COLUMN circle_id SET DEFAULT 'legacy-friends';
ALTER TABLE public.fitness_likes ALTER COLUMN circle_id SET DEFAULT 'legacy-friends';
CREATE FUNCTION public.fitness_legacy_post_share() RETURNS trigger LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
BEGIN
 IF current_setting('fitness.post_scope',true) IS NULL THEN
  INSERT INTO fitness_post_circles(circle_id,post_id) VALUES('legacy-friends',NEW.id);
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER fitness_legacy_post_share AFTER INSERT ON public.fitness_posts FOR EACH ROW EXECUTE FUNCTION public.fitness_legacy_post_share();
CREATE OR REPLACE FUNCTION public.fitness_toggle_like(p_post bigint,p_user text) RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE result jsonb;
BEGIN
 result:=fitness_circle_action(p_user,'like',jsonb_build_object('circle_id','legacy-friends','post_id',p_post));
 IF result ? 'error' THEN RAISE EXCEPTION 'circle access denied';END IF;
 RETURN EXISTS(SELECT 1 FROM fitness_likes WHERE post_id=p_post AND user_id=p_user AND circle_id='legacy-friends');
END $$;

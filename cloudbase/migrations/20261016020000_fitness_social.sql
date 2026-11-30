ALTER TABLE public.fitness_posts DROP CONSTRAINT fitness_posts_kind_check;
ALTER TABLE public.fitness_posts ADD CONSTRAINT fitness_posts_kind_check CHECK(char_length(btrim(kind)) BETWEEN 1 AND 32);
ALTER TABLE public.fitness_plans DROP CONSTRAINT fitness_plans_kind_check;
ALTER TABLE public.fitness_plans ADD CONSTRAINT fitness_plans_kind_check CHECK(char_length(btrim(kind)) BETWEEN 1 AND 32);
ALTER TABLE public.fitness_comments ADD COLUMN parent_id bigint REFERENCES public.fitness_comments(id);
CREATE INDEX fitness_comments_parent ON public.fitness_comments(parent_id);
CREATE TABLE public.fitness_friend_requests (
 id text PRIMARY KEY,sender_id text NOT NULL REFERENCES public.fitness_users(id),recipient_id text NOT NULL REFERENCES public.fitness_users(id),
 status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','declined','cancelled')),
 created bigint NOT NULL DEFAULT extract(epoch from now())::bigint,updated bigint NOT NULL DEFAULT extract(epoch from now())::bigint,
 CHECK(sender_id<>recipient_id)
);
CREATE UNIQUE INDEX fitness_friend_requests_pending ON public.fitness_friend_requests(least(sender_id,recipient_id),greatest(sender_id,recipient_id)) WHERE status='pending';
CREATE INDEX fitness_friend_requests_inbox ON public.fitness_friend_requests(recipient_id,status,created DESC);
CREATE TABLE public.fitness_friendships (
 user_low text NOT NULL REFERENCES public.fitness_users(id),user_high text NOT NULL REFERENCES public.fitness_users(id),
 created bigint NOT NULL DEFAULT extract(epoch from now())::bigint,PRIMARY KEY(user_low,user_high),CHECK(user_low<user_high)
);
CREATE TABLE public.fitness_direct_messages (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,sender_id text NOT NULL REFERENCES public.fitness_users(id),recipient_id text NOT NULL REFERENCES public.fitness_users(id),
 text text NOT NULL CHECK(char_length(text) BETWEEN 1 AND 1000),created timestamptz NOT NULL DEFAULT now(),CHECK(sender_id<>recipient_id)
);
CREATE INDEX fitness_dm_sender ON public.fitness_direct_messages(sender_id,recipient_id,id DESC);
CREATE INDEX fitness_dm_recipient ON public.fitness_direct_messages(recipient_id,sender_id,id DESC);
DO $$ DECLARE t text;BEGIN
 FOREACH t IN ARRAY ARRAY['fitness_friend_requests','fitness_friendships','fitness_direct_messages'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,anon,authenticated',t);
  EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON TABLE public.%I TO service_role',t);
 END LOOP;
END $$;
GRANT USAGE,SELECT ON SEQUENCE public.fitness_direct_messages_id_seq TO service_role;
CREATE FUNCTION public.fitness_friend_action(p_actor text,p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE peer text:=p->>'user_id';r fitness_friend_requests;msg fitness_direct_messages;lo text;hi text;peer_status text;
BEGIN
 IF p_action IN ('accept','decline','cancel') THEN
  SELECT * INTO r FROM fitness_friend_requests WHERE id=p->>'request_id';
  IF r.id IS NULL THEN RETURN jsonb_build_object('error','好友申请不存在','status',404);END IF;
  IF (p_action IN ('accept','decline') AND r.recipient_id<>p_actor) OR (p_action='cancel' AND r.sender_id<>p_actor) THEN RETURN jsonb_build_object('error','无权处理这条申请','status',403);END IF;
  peer:=CASE WHEN r.sender_id=p_actor THEN r.recipient_id ELSE r.sender_id END;
 END IF;
 IF peer IS NULL OR peer=p_actor THEN RETURN jsonb_build_object('error','好友用户无效','status',400);END IF;
 PERFORM id FROM fitness_users WHERE id IN (p_actor,peer) ORDER BY id FOR UPDATE;
 IF NOT EXISTS(SELECT 1 FROM fitness_users WHERE id=p_actor AND status='active') THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 SELECT status INTO peer_status FROM fitness_users WHERE id=peer;
 IF peer_status IS NULL OR (peer_status<>'active' AND p_action<>'remove') THEN RETURN jsonb_build_object('error','对方账号暂不可用','status',404);END IF;
 lo:=least(p_actor,peer);hi:=greatest(p_actor,peer);
 IF p_action='request' THEN
  IF EXISTS(SELECT 1 FROM fitness_friendships WHERE user_low=lo AND user_high=hi) THEN RETURN jsonb_build_object('ok',true,'alreadyFriends',true);END IF;
  SELECT * INTO r FROM fitness_friend_requests WHERE least(sender_id,recipient_id)=lo AND greatest(sender_id,recipient_id)=hi AND status='pending';
  IF r.id IS NOT NULL THEN
   IF r.sender_id=peer THEN RETURN jsonb_build_object('error','对方已发来申请，请在好友申请中接受','status',409);END IF;
   RETURN jsonb_build_object('ok',true,'request_id',r.id);
  END IF;
  IF (SELECT count(*) FROM fitness_friend_requests WHERE sender_id=p_actor AND status='pending')>=50 THEN RETURN jsonb_build_object('error','待处理好友申请过多','status',409);END IF;
  INSERT INTO fitness_friend_requests(id,sender_id,recipient_id) VALUES(p->>'id',p_actor,peer) RETURNING * INTO r;
  RETURN jsonb_build_object('ok',true,'request_id',r.id);
 ELSIF p_action IN ('accept','decline','cancel') THEN
  SELECT * INTO r FROM fitness_friend_requests WHERE id=r.id FOR UPDATE;
  IF r.status<>'pending' THEN RETURN jsonb_build_object('error','该申请已处理，请刷新','status',409);END IF;
  IF p_action='accept' THEN
   IF (SELECT count(*) FROM fitness_friendships WHERE user_low=p_actor OR user_high=p_actor)>=200 OR (SELECT count(*) FROM fitness_friendships WHERE user_low=peer OR user_high=peer)>=200 THEN RETURN jsonb_build_object('error','已达好友内测数量上限','status',409);END IF;
   INSERT INTO fitness_friendships(user_low,user_high) VALUES(lo,hi) ON CONFLICT DO NOTHING;
  END IF;
  UPDATE fitness_friend_requests SET status=CASE p_action WHEN 'accept' THEN 'accepted' WHEN 'decline' THEN 'declined' ELSE 'cancelled' END,updated=extract(epoch from now())::bigint WHERE id=r.id;
 ELSIF p_action='remove' THEN
  DELETE FROM fitness_friendships WHERE user_low=lo AND user_high=hi;
 ELSIF p_action='message' THEN
  IF NOT EXISTS(SELECT 1 FROM fitness_friendships WHERE user_low=lo AND user_high=hi) THEN RETURN jsonb_build_object('error','请先成为好友再私聊','status',403);END IF;
  INSERT INTO fitness_direct_messages(sender_id,recipient_id,text) VALUES(p_actor,peer,p->>'text') RETURNING * INTO msg;
  RETURN jsonb_build_object('ok',true,'message',to_jsonb(msg));
 ELSE RAISE EXCEPTION 'unsupported friend action';END IF;
 RETURN jsonb_build_object('ok',true);
END $$;
REVOKE ALL ON FUNCTION public.fitness_friend_action(text,text,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.fitness_friend_action(text,text,jsonb) TO service_role;

CREATE OR REPLACE FUNCTION public.fitness_circle_action(p_actor text,p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u fitness_users;c fitness_circles;m fitness_memberships;target fitness_memberships;post fitness_posts;reply fitness_comments;cid text:=p->>'circle_id'; n integer;kind text;ident bigint;flag boolean;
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
      IF p_action='comment' THEN
       IF p->>'parent_id' IS NOT NULL AND NOT EXISTS(SELECT 1 FROM fitness_comments WHERE id=(p->>'parent_id')::bigint AND post_id=ident AND circle_id=cid AND NOT hidden) THEN RETURN jsonb_build_object('error','回复的评论不存在或不在此圈子','status',404);END IF;
       INSERT INTO fitness_comments(post_id,user_id,text,circle_id,parent_id) VALUES(ident,u.id,p->>'text',cid,(p->>'parent_id')::bigint) RETURNING * INTO reply;
       RETURN jsonb_build_object('ok',true,'comment',to_jsonb(reply));
      ELSE
       DELETE FROM fitness_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id;
       IF NOT FOUND THEN INSERT INTO fitness_likes(post_id,user_id,circle_id) VALUES(ident,u.id,cid);END IF;
       RETURN jsonb_build_object('ok',true,'liked',EXISTS(SELECT 1 FROM fitness_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id),'likes',(SELECT count(*) FROM fitness_likes WHERE circle_id=cid AND post_id=ident));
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

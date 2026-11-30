-- Initial friend-test photos stay in persistent PostgreSQL, behind app auth.
-- Move bytes to a dedicated object-storage bucket before expanding test capacity.
ALTER TABLE public.fitness_photos ADD COLUMN data text NOT NULL DEFAULT '';
ALTER TABLE public.fitness_photos ADD CONSTRAINT fitness_photo_data_limit CHECK(octet_length(data)<=6990508);
CREATE FUNCTION public.fitness_rate_limit(p_bucket text,p_limit integer,p_window integer)
RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE n integer; stamp bigint:=extract(epoch from now())::bigint;
BEGIN
 INSERT INTO fitness_rate(bucket,start,count) VALUES(p_bucket,stamp,1)
 ON CONFLICT(bucket) DO UPDATE SET
 count=CASE WHEN stamp-fitness_rate.start>=p_window THEN 1 ELSE fitness_rate.count+1 END,
 start=CASE WHEN stamp-fitness_rate.start>=p_window THEN stamp ELSE fitness_rate.start END
 RETURNING count INTO n;
 DELETE FROM fitness_rate WHERE start<stamp-86400;
 RETURN n>p_limit;
END $$;
CREATE FUNCTION public.fitness_account_action(p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u fitness_users; target fitness_users; stamp bigint:=extract(epoch from now())::bigint; act text;
BEGIN
 IF p_action='register' THEN
  INSERT INTO fitness_users(id,name,username,password_hash,recovery_hash,created_at)
   VALUES(p->>'id',p->>'name',p->>'username',p->>'password_hash',p->>'recovery_hash',stamp) RETURNING * INTO u;
  act:='account.register';
 ELSE
  SELECT * INTO u FROM fitness_users WHERE id=p->>'id' FOR UPDATE;
  IF NOT FOUND OR u.status<>'active' THEN RETURN jsonb_build_object('error','账号暂不可用');END IF;
  IF p_action='recover' THEN
   IF u.recovery_hash<>p->>'expected_hash' THEN RETURN jsonb_build_object('error','账号或恢复码无效');END IF;
   UPDATE fitness_users SET password_hash=p->>'password_hash',recovery_hash=p->>'recovery_hash' WHERE id=u.id;
   DELETE FROM fitness_sessions WHERE user_id=u.id;act:='account.recover';
  ELSE
   IF u.password_hash<>p->>'expected_hash' THEN RETURN jsonb_build_object('error','账号已更新，请重新登录');END IF;
   IF p_action='password' THEN
    UPDATE fitness_users SET password_hash=p->>'password_hash' WHERE id=u.id;
    DELETE FROM fitness_sessions WHERE user_id=u.id;act:='account.password';
   ELSIF p_action='rotate' THEN
    UPDATE fitness_users SET recovery_hash=p->>'recovery_hash' WHERE id=u.id;act:='account.recovery.rotate';
   ELSIF p_action='login' THEN act:='account.login';
   ELSIF p_action='admin_status' THEN
    IF u.role<>'admin' THEN RETURN jsonb_build_object('error','无管理员权限');END IF;
    SELECT * INTO target FROM fitness_users WHERE id=p->>'target_id' FOR UPDATE;
    IF NOT FOUND OR target.role='admin' OR target.id=u.id OR p->>'status' NOT IN ('active','disabled') THEN RETURN jsonb_build_object('error','用户或状态无效');END IF;
    UPDATE fitness_users SET status=p->>'status' WHERE id=target.id;
    IF p->>'status'='disabled' THEN DELETE FROM fitness_sessions WHERE user_id=target.id;END IF;
    act:='admin.user.'||(p->>'status');
   ELSE RAISE EXCEPTION 'unsupported account action'; END IF;
  END IF;
 END IF;
 IF p_action IN ('register','login','password') THEN
  DELETE FROM fitness_sessions WHERE expires<=stamp;
  INSERT INTO fitness_sessions(token_hash,user_id,created,expires,client)
   VALUES(p->>'token_hash',u.id,stamp,stamp+604800,p->>'client');
 END IF;
 INSERT INTO fitness_audit(actor_id,action,target_id,created) VALUES(u.id,act,coalesce(p->>'target_id',u.id),stamp);
 RETURN jsonb_build_object('ok',true);
END $$;
CREATE FUNCTION public.fitness_toggle_like(p_post bigint,p_user text)
RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
BEGIN
 -- Serialize per post so simultaneous toggles cannot race.
 PERFORM 1 FROM fitness_posts WHERE id=p_post FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'post not found';END IF;
 DELETE FROM fitness_likes WHERE post_id=p_post AND user_id=p_user;
 IF FOUND THEN RETURN false;END IF;
 INSERT INTO fitness_likes VALUES(p_post,p_user); RETURN true;
END $$;
REVOKE ALL ON FUNCTION public.fitness_rate_limit(text,integer,integer),public.fitness_account_action(text,jsonb),public.fitness_toggle_like(bigint,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.fitness_rate_limit(text,integer,integer),public.fitness_account_action(text,jsonb),public.fitness_toggle_like(bigint,text) TO service_role;

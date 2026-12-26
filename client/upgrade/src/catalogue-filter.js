export function matchesAvatar(row, avatar){
  if(!avatar || !avatar.sex || !Number.isFinite(Number(avatar.age)))return false;
  const sex=String(row.sex || '').toLowerCase();
  if(sex && sex!=='unisex' && sex!=='all' && sex!==String(avatar.sex).toLowerCase())return false;
  const age=Number(avatar.age);
  if(row.min_age!=null && age<Number(row.min_age))return false;
  if(row.max_age!=null && age>Number(row.max_age))return false;
  return true;
}

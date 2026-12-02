panels = {
{{9,6,6,8,50},{5,5,7,9,5},{5},{{1,2},{1,3}},{5,7,9}},
{{8,4,4,9},{5,5,5,7},{},{{1,2},{1,3},{1,4},{2,4},{3,4}},{5,7}},
{{50,40,35,15,20},{3,4,6,8,8},{1,2,3,5},{},{8}},
{{7,2,5,5},{3,3,5,5},{},{{1,2},{1,3},{1,4},{3,4}},{3,5}}};
solve[weights_, days_, blocked_, edges_, cut_] := Module[{xs, constr, val, sols, proof},
  xs = Array[x,Length[weights]];
  constr = And @@ Join[Thread[0 <= xs],Thread[xs <= 1],(xs[[#]] == 0 & /@ Union[blocked,Flatten[Position[days, _?(# > cut &)]]]),((xs[[#[[1]]]] + xs[[#[[2]]]] <= 1) & /@ edges)];
  val = First[Maximize[{weights.xs,constr},xs,Integers]];
  sols = Sort[FromCharacterCode[64+Flatten[Position[#,1]]] & /@ (xs /. Solve[constr && weights.xs == val,xs,Integers])];
  proof = Resolve[Exists[Evaluate[xs], constr && weights.xs > val], Integers];
  {cut,val,sols,proof}];
{$Version,Table[solve[p[[1]],p[[2]],p[[3]],p[[4]],#] & /@ p[[5]],{p,panels}]}

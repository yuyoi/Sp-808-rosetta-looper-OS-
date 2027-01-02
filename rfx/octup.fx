name = 'Octave up'
s = x * x
dc = prev(dc) + 0.002 * (s - prev(dc))
out = clip(2 * (s - dc))

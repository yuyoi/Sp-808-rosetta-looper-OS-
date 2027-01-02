name = 'Warm'
y = tanh(x * 1.5 + 0.1)
low = prev(low) + 0.25 * (y - prev(low))
dc = prev(dc) + 0.001 * (low - prev(dc))
out = 0.3 * x + 0.7 * (low - dc)

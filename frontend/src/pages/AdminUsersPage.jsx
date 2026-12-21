import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  MenuItem,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material';

import {
  createAuthInvitation,
  deactivateAuthUser,
  getAuthUsers,
} from '../api/auth';
import { useRuntime } from '../contexts/RuntimeContext';

function AdminUsersPage() {
  const queryClient = useQueryClient();
  const { auth } = useRuntime();
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('user');
  const [invitation, setInvitation] = useState(null);
  const usersQuery = useQuery({
    queryKey: ['authUsers'],
    queryFn: getAuthUsers,
  });
  const invitationMutation = useMutation({
    mutationFn: createAuthInvitation,
    onSuccess: (data) => {
      setInvitation(data);
      setEmail('');
      queryClient.invalidateQueries({ queryKey: ['authUsers'] });
    },
  });
  const deactivateMutation = useMutation({
    mutationFn: deactivateAuthUser,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['authUsers'] }),
  });

  const error = (
    invitationMutation.error?.response?.data?.detail
    || deactivateMutation.error?.response?.data?.detail
    || usersQuery.error?.response?.data?.detail
    || invitationMutation.error?.message
    || deactivateMutation.error?.message
    || usersQuery.error?.message
  );

  return (
    <Stack spacing={2} sx={{ maxWidth: 960, mx: 'auto', p: { xs: 1, sm: 2 } }}>
      <Box>
        <Typography variant="h4" component="h1">User accounts</Typography>
        <Typography color="text.secondary">
          Invite users and require each account to enroll authenticator MFA.
        </Typography>
      </Box>

      <Paper sx={{ p: 2 }}>
        <Stack
          component="form"
          direction={{ xs: 'column', sm: 'row' }}
          spacing={2}
          onSubmit={(event) => {
            event.preventDefault();
            setInvitation(null);
            invitationMutation.mutate({ email, role });
          }}
        >
          <TextField
            label="Email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
            fullWidth
          />
          <TextField
            label="Role"
            select
            value={role}
            onChange={(event) => setRole(event.target.value)}
            sx={{ minWidth: { sm: 140 } }}
          >
            <MenuItem value="user">User</MenuItem>
            <MenuItem value="admin">Admin</MenuItem>
          </TextField>
          <Button
            type="submit"
            variant="contained"
            disabled={!email || invitationMutation.isPending}
            sx={{ minWidth: 140 }}
          >
            {invitationMutation.isPending ? <CircularProgress size={20} /> : 'Create invite'}
          </Button>
        </Stack>
      </Paper>

      {invitation && (
        <Alert severity="success">
          Send this 24-hour invitation token securely to {invitation.email}. It can only be used
          once.
          <Box
            component="code"
            sx={{ display: 'block', mt: 1, overflowWrap: 'anywhere', userSelect: 'all' }}
          >
            {invitation.token}
          </Box>
        </Alert>
      )}

      {error && <Alert severity="error">{error}</Alert>}

      <Paper>
        {usersQuery.isLoading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}>
            <CircularProgress />
          </Box>
        ) : (
          <Table size="small" aria-label="User accounts">
            <TableHead>
              <TableRow>
                <TableCell>Email</TableCell>
                <TableCell>Role</TableCell>
                <TableCell>Status</TableCell>
                <TableCell align="right">Action</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {(usersQuery.data || []).map((user) => {
                const isCurrentUser = user.id === auth?.user?.id;
                return (
                  <TableRow key={user.id}>
                    <TableCell>{user.email}</TableCell>
                    <TableCell>{user.role}</TableCell>
                    <TableCell>{user.is_active ? 'Active' : 'Pending or disabled'}</TableCell>
                    <TableCell align="right">
                      <Button
                        color="error"
                        size="small"
                        disabled={
                          isCurrentUser
                          || !user.is_active
                          || deactivateMutation.isPending
                        }
                        onClick={() => {
                          if (window.confirm(`Deactivate ${user.email}?`)) {
                            deactivateMutation.mutate(user.id);
                          }
                        }}
                      >
                        Deactivate
                      </Button>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}
      </Paper>
    </Stack>
  );
}

export default AdminUsersPage;
